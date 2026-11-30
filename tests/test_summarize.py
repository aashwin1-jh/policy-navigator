import json
import sys

import pytest

from src import config, find, summarize, summary_store
from tests.conftest import SECTIONS, block, cit, fake, section

PILOT = "(a) The pilot in command of an aircraft operated by an airline shall report as soon as practicable to the Director the occurrence onboard of any death or ill person among passengers or crew."
GOOD = [block("The pilot in command of an airline aircraft shall report any death or illness onboard to the Director as soon as practicable.", cit(0, PILOT))]
DRIFT = [block("The pilot in command must report any death onboard.", cit(0, PILOT))]          # source says 'shall'


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch, index):
    monkeypatch.setattr(summary_store, "SUMMARIES_PATH", tmp_path / "summaries.json")
    return tmp_path / "summaries.json"


def scripted(*answers):
    queue = list(answers)
    return fake(lambda kind, kw: queue.pop(0))


def creates(client):
    return [kw for kind, kw in client.calls if kind == "create"]


def test_a_document_summary_is_cited_verified_and_records_what_it_covered():
    client = scripted(GOOD)
    s = summarize.summarize("ecfr-42-70:70.11", client=client, use_level2=False)
    assert s["status"] == "verified" and s["mode"] == "document_summary" and s["attempts"] == 1
    assert s["statements"][0]["citations"][0]["section_id"] == "ecfr-42-70:70.11"
    assert [p["id"] for p in s["passages"]] == ["ecfr-42-70:70.11"] and not s["partial"] and s["covered_sections"] == s["total_sections"] == 1
    sent = creates(client)[0]["messages"][0]["content"]
    assert "document_summary" in sent[-1]["text"] and sum(c["type"] == "document" for c in sent) == 1


def test_funding_notices_use_the_field_summary_and_the_model_sees_the_whole_notice():
    ceiling = "Award ceiling: $5,000,000"
    client = scripted([block("award_amount: Award ceiling: $5,000,000", cit(0, ceiling)), block("\ndeadline: not stated in these sources")])
    s = summarize.summarize("gg-1", client=client, use_level2=False)
    assert s["mode"] == "summary" and s["status"] == "verified"
    docs = [c for c in creates(client)[0]["messages"][0]["content"] if c["type"] == "document"]
    assert len(docs) == 2                                                  # Award information AND Key dates


def test_a_failed_check_retries_once_with_the_reasons_then_succeeds():
    client = scripted(DRIFT, GOOD)
    s = summarize.summarize("ecfr-42-70:70.11", client=client, use_level2=False)
    assert s["status"] == "verified" and s["attempts"] == 2
    assert "failed these checks" in creates(client)[1]["messages"][0]["content"][-1]["text"]


def test_two_failures_withhold_the_summary_and_never_store_unverified_statements():
    s = summarize.summarize("ecfr-42-70:70.11", client=scripted(DRIFT, DRIFT), use_level2=False)
    assert s["status"] == "withheld" and s["statements"] == [] and s["passages"] == [] and "'must'" in s["problems"][0]
    resp = summarize.as_response(s)
    assert resp["status"] == "withheld" and resp["message"] == config.NOT_ADDRESSED


def many(n):
    return [block(f"Statement {chr(65 + i)}: the pilot shall report.", cit(0, PILOT)) for i in range(n)]   # letters, not digits: digits would be flagged


def test_an_overlong_summary_is_retried_once_and_the_shorter_one_is_used():
    client = scripted(many(11), many(5))
    s = summarize.summarize("ecfr-42-70:70.11", client=client, use_level2=False)
    assert len(s["statements"]) == 5 and s["attempts"] == 2 and not s["warnings"]
    assert "write at most 8 short ones" in creates(client)[1]["messages"][0]["content"][-1]["text"]


def test_if_the_retry_is_still_too_long_or_fails_the_faithful_long_summary_is_kept_with_a_note():
    still_long = summarize.summarize("ecfr-42-70:70.11", client=scripted(many(11), many(10)), use_level2=False)
    assert still_long["status"] == "verified" and len(still_long["statements"]) == 10 and "Longer than" in still_long["warnings"][0]
    retry_fails = summarize.summarize("ecfr-42-70:70.11", client=scripted(many(11), DRIFT), use_level2=False)
    assert retry_fails["status"] == "verified" and len(retry_fails["statements"]) == 11 and "Longer than" in retry_fails["warnings"][0]


def test_a_long_document_is_summarized_from_its_first_sections_and_says_so(tmp_path, monkeypatch):
    long = [section(f"fr-long:{i}", "policy", "federal_register", "A very long notice", f"Part {i}",
                    " ".join(f"word{i}" for _ in range(500)) + ".", date="2026-11-01") for i in range(1, 11)]
    index = tmp_path / "long.jsonl"
    index.write_text("\n".join(json.dumps(s) for s in long))
    monkeypatch.setattr(config, "INDEX_PATH", index)
    passages, covered, total = summarize.passages_for("fr-long")
    assert (covered, total) == (6, 10) and len(passages) == 6                  # 6 x 500 words fits in the 3,000 budget
    cited = [block("Part 1 says word1 many times.", cit(0, "word1 word1 word1"))]
    s = summarize.summarize("fr-long", client=scripted(cited), use_level2=False)
    resp = summarize.as_response(s)
    assert s["partial"] and "first 6 of 10 sections" in resp["reason"] and "first 6 of 10 sections" in resp["warnings"][-1]


def test_summaries_are_cached_and_a_changed_document_makes_them_stale(store, index, monkeypatch, tmp_path):
    s = summarize.summarize("ecfr-42-70:70.11", client=scripted(GOOD), use_level2=False)
    summarize.save(s)
    assert summarize.get_cached("ecfr-42-70:70.11")["statements"] == s["statements"]
    changed = [dict(x, text=x["text"] + " An amendment was added.") if x["id"] == "ecfr-42-70:70.11" else x for x in SECTIONS]
    new_index = tmp_path / "changed.jsonl"
    new_index.write_text("\n".join(json.dumps(x) for x in changed))
    monkeypatch.setattr(config, "INDEX_PATH", new_index)
    assert summarize.get_cached("ecfr-42-70:70.11") is None                    # text changed: never shown as current
    assert summarize.get_cached("gg-1") is None                                # never summarized


def test_no_api_call_unless_generation_is_explicitly_allowed():
    client = scripted(GOOD)
    assert summarize.get_or_create("ecfr-42-70:70.11", client=client) is None and client.calls == []
    made = summarize.get_or_create("ecfr-42-70:70.11", client=client, allow_generate=True)
    assert made["status"] == "verified" and summarize.get_cached("ecfr-42-70:70.11")
    assert len(client.calls) == 1
    summarize.get_or_create("ecfr-42-70:70.11", client=client, allow_generate=True)   # cached: no second call
    assert len(client.calls) == 1


def test_as_response_renders_like_any_other_answer():
    from src.render import answer_markdown, shown_passages
    resp = summarize.as_response(summarize.summarize("ecfr-42-70:70.11", client=scripted(GOOD), use_level2=False))
    assert resp["status"] == "answered" and "shall report" in answer_markdown(resp)
    assert [p["id"] for p in shown_passages(resp)] == ["ecfr-42-70:70.11"]


def test_dry_run_counts_documents_and_spends_nothing(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["summarize", "--all", "--dry-run"])
    monkeypatch.setattr(summarize, "get_client", lambda: pytest.fail("a dry run must not create a client"))
    summarize.main()
    assert f"{find.stats()['documents']} of {find.stats()['documents']} documents need a summary" in capsys.readouterr().out
