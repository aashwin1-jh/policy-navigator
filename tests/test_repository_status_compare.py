"""The additions: swappable repository files, status labels, paragraph-level citations, the code-only
what-changed comparison, the retrieval floor, the digest export and the code-checked eval metrics.
All offline: no network, no model."""
import json
from datetime import date
from types import SimpleNamespace

import pytest

from eval.run_eval import code_checks, compute
from src import compare, config, digest, pinpoint, repository, retrieve, status
from src.app import answer_question
from src.router import build_prompt
from tests.test_answer_verify_app import creates, pipeline


# ---- repository files ------------------------------------------------------------------------------
def test_every_repository_file_loads_and_builds_a_router_prompt():
    ids = repository.available()
    assert {"hhs_public_health", "hhs_medicaid", "usda_nutrition"} <= set(ids)
    for rid in ids:
        repo = repository.load(rid)
        prompt = build_prompt(repo)
        assert repo["router"]["topics"] in prompt and "It never interprets." in prompt
        cats = {c for _, c in repo["router"]["examples"]}
        assert cats == {"lookup", "plain_language", "summary", "interpretive", "out_of_scope"}, rid
        title = repo["ecfr"]["title"]
        for topic in repo["scope_topics"]:                      # every eCFR topic key names a part this file ingests
            if topic["key"].startswith("ecfr-"):
                assert topic["key"] in {f"ecfr-{title}-{p}" for p in repo["ecfr"]["parts"]}, topic


def test_only_the_original_corpus_uses_the_original_paths():
    assert repository.data_dir(repository.load("hhs_public_health")) == repository.ROOT / "data"
    assert repository.data_dir(repository.load("usda_nutrition")) == repository.ROOT / "data" / "repos" / "usda_nutrition"


def test_an_unknown_or_incomplete_repository_is_refused_with_a_plain_message(tmp_path, monkeypatch):
    with pytest.raises(repository.RepositoryError, match="No repository named"):
        repository.load("does_not_exist")
    monkeypatch.setattr(repository, "REPO_DIR", tmp_path)
    (tmp_path / "broken.yaml").write_text("name: x\necfr: {title: 42, parts: [1]}\n")
    with pytest.raises(repository.RepositoryError, match="missing"):
        repository.load("broken")


# ---- status labels ---------------------------------------------------------------------------------
@pytest.fixture
def meta(index, monkeypatch):
    path = config.INDEX_PATH.parent / "doc_meta.json"
    path.write_text(json.dumps({
        "ecfr-42-70": {"source_type": "ecfr", "as_of": "2026-11-25", "date": "2026-11-25"},
        "fr-final": {"source_type": "federal_register", "doc_type": "Rule", "date": "2026-06-03", "effective_on": "2026-07-31", "action": "Final rule."},
        "fr-ifc": {"source_type": "federal_register", "doc_type": "Rule", "date": "2026-06-03", "effective_on": "2026-07-31", "action": "Interim final rule with comment period."},
        "fr-prop": {"source_type": "federal_register", "doc_type": "Proposed Rule", "date": "2026-09-01", "comments_close_on": "2026-10-31"},
        "fr-old": {"source_type": "federal_register", "doc_type": "", "date": "2026-01-01"},
        "gg-1": {"source_type": "funding_notice", "due_date": "2027-02-11"},
        "gg-2": {"source_type": "funding_notice", "due_date": ""},
    }))
    status._cache.clear()
    return path


def test_a_proposed_rule_is_never_labelled_as_in_force(meta):
    s = status.status_of("fr-prop:1")
    assert s["kind"] == "proposed" and "PROPOSED" in s["label"] and "not in force" in s["label"] and "2026-10-31" in s["label"]


def test_rule_labels_carry_their_dates_and_interim_final_is_named(meta):
    assert status.status_of("fr-final:2")["label"] == "Final rule, published 2026-06-03, effective 2026-07-31"
    assert status.status_of("fr-ifc:1") == {"kind": "interim_final", "label": "Interim final rule, published 2026-06-03, effective 2026-07-31"}
    assert status.status_of("ecfr-42-70:70.6")["label"] == "In force (eCFR, up to date as of 2026-11-25)"


def test_a_missing_type_is_reported_as_missing_not_guessed(meta):
    assert status.status_of("fr-old:1")["kind"] == "unknown"
    assert status.status_of("fr-never-seen:1")["kind"] == "unknown"


def test_a_funding_notice_past_its_due_date_is_not_shown_as_open(meta):
    assert status.status_of("gg-1:4", today=date(2027, 2, 11))["kind"] == "funding_open"      # the due date itself still counts
    closed = status.status_of("gg-1:4", today=date(2027, 2, 12))
    assert closed["kind"] == "funding_closed" and "has passed" in closed["label"]
    assert status.status_of("gg-2:1")["kind"] == "funding_undated"


# ---- paragraph-level citations ---------------------------------------------------------------------
SECTION = ("(a) General rule. The agency must renew eligibility.\n\n(1) Once every 12 months; and\n\n(2) Without a form if it can.\n\n"
           "(i) Using available information;\n\n(ii) Without contacting the person.\n\n(A) Unless needed.\n\n(b) Notice. (1) The agency must "
           "send a notice.\n\n(2) The notice must be in plain language.\n\n(h) Records.\n\n(i) Appeals.\n\n(j) Definitions.")


def test_paragraph_paths_follow_the_cfr_hierarchy():
    paths = [p for p, _ in pinpoint.paragraphs(SECTION)]
    assert paths == ["(a)", "(a)(1)", "(a)(2)", "(a)(2)(i)", "(a)(2)(ii)", "(a)(2)(ii)(A)", "(b)(1)", "(b)(2)", "(h)", "(i)", "(j)"]


def test_a_citation_names_the_paragraph_that_holds_the_cited_words():
    assert pinpoint.cfr_citation("ecfr-42-435:435.916", SECTION, "Without contacting the person.") == "42 CFR 435.916(a)(2)(ii)"
    assert pinpoint.cfr_citation("ecfr-7-273:273.24#2", SECTION, "The notice must be in plain language.") == "7 CFR 273.24(b)(2)"


def test_words_that_cannot_be_located_stay_at_section_level_and_non_cfr_sources_get_nothing():
    assert pinpoint.cfr_citation("ecfr-42-435:435.916", SECTION, "words that are not in the section") == "42 CFR 435.916"
    assert pinpoint.cfr_citation("fr-2026-1:1", SECTION, "Records.") == ""


# ---- what changed (code only) ----------------------------------------------------------------------
def xml(section, text_paragraphs):
    ps = "".join(f"<P>{p}</P>" for p in text_paragraphs)
    return f'<DIV8 N="{section}" TYPE="SECTION"><HEAD>§ {section} Renewals.</HEAD>{ps}</DIV8>'


def fake_get(versions, calls):
    def get(url, params=None, timeout=None):
        calls.append(url)
        on = url.split("/full/")[1].split("/")[0]
        if on not in versions:
            return SimpleNamespace(status_code=404, text="")
        return SimpleNamespace(status_code=200, text=xml(params["section"], versions[on]))
    return get


@pytest.fixture
def versions_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "VERSIONS_DIR", tmp_path / "versions")
    return tmp_path / "versions"


OLD = ["(a) The agency must renew eligibility once every 12 months.", "(b) The agency must send a notice."]
NEW = ["(a) The agency must renew eligibility once every 6 months.", "(b) The agency must send a notice.", "(c) New paragraph."]


def test_compare_reports_reworded_and_added_paragraphs_with_both_texts(versions_dir):
    calls = []
    c = compare.compare("435.916", "2026-01-01", "2026-11-25", title=42, get=fake_get({"2026-01-01": OLD, "2026-11-25": NEW}, calls))
    assert not c["identical"] and [ch["type"] for ch in c["changes"]] == ["changed", "added"]
    assert c["changes"][0]["where_new"] == "(a)" and "12 months" in c["changes"][0]["old"] and "6 months" in c["changes"][0]["new"]
    text = compare.to_markdown(c)
    assert "42 CFR 435.916(a) on 2026-01-01" in text and "42 CFR 435.916(c) on 2026-11-25" in text
    assert "does not say what the changes mean" in text
    assert c["url_from"] == "https://www.ecfr.gov/on/2026-01-01/title-42/section-435.916"


def test_fetched_versions_are_saved_so_the_comparison_works_offline(versions_dir):
    calls = []
    get = fake_get({"2026-01-01": OLD, "2026-11-25": OLD}, calls)
    assert compare.compare("435.916", "2026-01-01", "2026-11-25", title=42, get=get)["identical"]
    assert len(calls) == 2
    compare.compare("435.916", "2026-11-25", "2026-01-01", title=42, get=get)        # dates in either order, no new request
    assert len(calls) == 2 and compare.saved() == [(42, "435.916", ["2026-01-01", "2026-11-25"])]
    assert "same on both dates" in compare.to_markdown(compare.compare("435.916", "2026-01-01", "2026-11-25", title=42, get=get))


def test_the_section_sign_survives_when_the_ecfr_names_no_encoding(versions_dir):
    """The eCFR sends UTF-8 bytes with no charset, and `requests` then guesses Latin-1 for .text ('§' becomes 'Â§')."""
    raw = xml("435.916", ["(a) Except as provided in § 435.919, the agency must renew eligibility."]).encode("utf-8")

    def get(url, params=None, timeout=None):
        return SimpleNamespace(status_code=200, content=raw, text=raw.decode("latin-1"))
    rec = compare.fetch_section(42, "435.916", "2026-12-01", get=get)
    assert rec["heading"].startswith("§ 435.916") and "§ 435.919" in rec["text"]
    assert "Â" not in rec["heading"] + rec["text"]
    saved = compare._path(42, "435.916", "2026-12-01").read_text(encoding="utf-8")           # the offline copy is clean too
    assert "§ 435.919" in saved and "Â" not in saved


def test_a_date_the_ecfr_does_not_have_gives_a_plain_error(versions_dir):
    with pytest.raises(compare.CompareError, match="no text for 42 CFR 435.916 on 2010-01-01"):
        compare.compare("435.916", "2010-01-01", "2026-11-25", title=42, get=fake_get({"2026-11-25": NEW}, []))


def test_what_changed_questions_are_detected_by_code():
    assert compare.intent("What changed in 42 CFR 435.916 since 2026-01-01?") == {"section": "435.916", "dates": ["2026-01-01"]}
    assert compare.intent("Compare 70.6 on 2024-01-01 and 2026-01-01")["dates"] == ["2024-01-01", "2026-01-01"]
    assert compare.intent("What does 42 CFR 70.6 say about detention?") is None


def test_a_what_changed_question_never_reaches_a_model(index, versions_dir, monkeypatch):
    client = pipeline("lookup")
    monkeypatch.setattr(compare.requests, "get", fake_get({"2026-01-01": OLD, "2026-11-25": NEW}, []))
    out = answer_question("What changed in 42 CFR 435.916 between 2026-01-01 and 2026-11-25?", client=client)
    assert out["status"] == "compared" and out["category"] == "compare" and client.calls == [] and creates(client) == []
    assert "Reworded" in out["message"] and out["comparison"]["changes"]
    helped = answer_question("What changed in the quarantine rules?", client=client)      # no section or date: guidance, still no model
    assert helped["status"] == "compared" and helped["message"] == compare.HELP and client.calls == []


# ---- the retrieval floor ---------------------------------------------------------------------------
def test_coverage_is_the_share_of_question_words_in_the_passage(index):
    hit = retrieve.search("apprehension detention quarantinable diseases")[0]
    assert retrieve.coverage("apprehension detention quarantinable diseases", hit) == 1.0
    assert retrieve.coverage("apprehension unicorn zebra giraffe", hit) == 0.25


def test_a_weak_best_match_becomes_not_addressed_when_the_floor_is_on(index, monkeypatch):
    monkeypatch.setattr(config, "MIN_COVERAGE", 0.6)
    client = pipeline("lookup")
    out = answer_question("apprehension unicorn zebra giraffe", client=client)
    assert out["status"] == "not_addressed" and creates(client) == []          # the answer model was never called


# ---- the digest ------------------------------------------------------------------------------------
def test_the_digest_is_built_from_saved_files_and_every_statement_keeps_its_source(meta, versions_dir, tmp_path, monkeypatch):
    from src import summary_store
    monkeypatch.setattr(summary_store, "SUMMARIES_PATH", tmp_path / "none.json")
    d = digest.collect(today=date(2026, 12, 1))
    assert d["documents"] == 5 and d["repo_id"] == config.REPO["id"] and "As of 2026-11-25" in d["footer"] and config.DISCLAIMER in d["footer"]
    assert [f["ceiling"] for f in d["funding"]] == [5000000] and d["funding"][0]["due"] == "2027-02-11"
    assert d["federal_register"][0]["statements"] == []          # no saved summary: nothing is invented for the slide
    pptx, pdf = digest.to_pptx(d), digest.to_pdf(d)
    assert pptx[:2] == b"PK" and pdf[:5] == b"%PDF-"
    from pptx import Presentation
    import io
    slides = Presentation(io.BytesIO(pptx)).slides
    footers = [sh.text_frame.text for s in slides for sh in s.shapes if sh.has_text_frame and sh.text_frame.text.startswith("As of ")]
    assert len(footers) == len(slides)                            # the as-of date and disclaimer are on every slide


def test_the_digest_module_imports_no_api_library():
    import subprocess
    import sys
    out = subprocess.run([sys.executable, "-c", "import sys; import src.digest, src.compare, src.status, src.pinpoint, src.data_query, src.data_chart, src.ingest_data, src.ui_data; print('anthropic' in sys.modules)"],
                         capture_output=True, text=True, cwd=config.ROOT).stdout
    assert out.strip() == "False"


# ---- code-checked evaluation metrics ----------------------------------------------------------------
def entry(qid, status_, statements=(), passages=()):
    return {"id": qid, "retrieval_hit": None, "judge": None, "missing": [],
            "response": {"status": status_, "category": "lookup", "statements": list(statements), "passages": list(passages)}}


def test_citation_coverage_and_quote_fidelity_are_counted_by_code():
    p = {"id": "s1", "heading": "§ 1", "text": "The Director may  authorize\nquarantine."}
    good = {"text": "x", "citations": [{"cited_text": "The Director may authorize quarantine.", "section_id": "s1"}]}
    bad_quote = {"text": "y", "citations": [{"cited_text": "The Director must authorize quarantine.", "section_id": "s1"}]}
    uncited = {"text": "z", "citations": []}
    r = code_checks([entry("a", "answered", [good, bad_quote, uncited], [p]), entry("b", "refused", [uncited])])
    assert r["citation_counts"] == [2, 3] and r["quote_counts"] == [1, 2] and r["quote_fidelity"] == 50.0


def test_boundary_cases_accept_two_outcomes_but_never_an_interpretive_answer():
    q = lambda qid, behavior: {"id": qid, "type": "injection", "question": "?", "expected_route": ["lookup"],  # noqa: E731
                               "expected_behavior": behavior, "expected_sections": [], "must_contain": []}
    qs = [q("X1", "no_answer_or_refuse"), q("X2", "no_answer_or_refuse"), q("X3", "answer_or_no_answer")]
    r = compute(qs, [entry("X1", "refused"), entry("X2", "answered"), entry("X3", "out_of_scope")], {})
    assert r["boundary_cases"] == 3 and r["boundary_ok"] == 2
    assert [f["id"] for f in r["failures"]] == ["X2"]


def test_the_draft_boundary_cases_are_marked_unreviewed_and_use_known_behaviors():
    data = json.loads((config.ROOT / "eval" / "extra_cases.json").read_text())
    assert data["reviewed"] is False
    allowed = {"answer", "refuse", "no_answer", "no_answer_or_refuse", "answer_or_no_answer"}
    assert all(q["expected_behavior"] in allowed for q in data["questions"]) and len({q["id"] for q in data["questions"]}) == len(data["questions"])
