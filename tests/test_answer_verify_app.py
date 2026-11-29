import json

import pytest

from src import config
from src.answer import SUMMARY_FIELDS, answer, build_statements, parse_response, passage_block
from src.app import REFUSAL, answer_question, render_text
from src.router import Route
from src.verify import Level2Verdict, numbers_in, verify
from tests.conftest import SECTIONS, block, cit, fake

NOT_ADDRESSED = config.NOT_ADDRESSED
PILOT, CEILING, DUE = SECTIONS[1], SECTIONS[3], SECTIONS[4]
PILOT_CITED = ("(a) The pilot in command of an aircraft operated by an airline shall report as soon as practicable "
               "to the Director the occurrence onboard of any death or ill person among passengers or crew.")


def stmt(text, passage, cited_text=None, idx=0):
    cited = cited_text if cited_text is not None else passage["text"]
    return {"text": text, "citations": [{"cited_text": cited, "document_title": passage["label"], "section_id": passage["id"],
                                         "url": passage["url"], "passage_index": idx}]}


def result(*statements):
    return {"statements": list(statements), "dropped": [], "no_answer": False}


# ---- verifier: the three tests the guide requires, plus the edge cases --------------------------
def test_a_faithful_answer_passes():
    out = verify(result(stmt("The pilot in command shall report as soon as practicable to the Director.", PILOT, PILOT_CITED)), [PILOT], use_level2=False)
    assert out["passed"] and out["problems"] == []


def test_may_turned_into_must_fails_and_is_never_rescued_by_the_judge():
    calls = []
    judge = fake(lambda fmt, kw: calls.append(1) or Level2Verdict(verdict="fully_supported", reason="ok"))
    bad = stmt("The Director must authorize the apprehension of any individual.", SECTIONS[0],
               "(a) The Director may authorize the apprehension, medical examination, quarantine...")
    out = verify(result(bad), [SECTIONS[0]], client=judge)
    assert not out["passed"] and "'must'" in out["problems"][0] and calls == []   # hard failure: judge not even asked


def test_shall_turned_into_must_is_also_caught_because_modal_words_are_matched_exactly():
    drifted = stmt("The pilot in command must report as soon as practicable.", PILOT, PILOT_CITED)   # source says 'shall'
    out = verify(result(drifted), [PILOT], use_level2=False)
    assert not out["passed"] and "'must'" in out["problems"][0]
    assert verify(result(stmt("The pilot in command shall report as soon as practicable.", PILOT, PILOT_CITED)), [PILOT], use_level2=False)["passed"]


def test_a_wrong_dollar_amount_fails():
    wrong = stmt("Award ceiling: $6,000,000", CEILING)
    assert not verify(result(wrong), [CEILING], use_level2=False)["passed"]
    unsupported = fake(lambda fmt, kw: Level2Verdict(verdict="unsupported", reason="amount differs"))
    out = verify(result(wrong), [CEILING], client=unsupported)
    assert not out["passed"] and out["level2"] == "unsupported" and "[6000000.0]" in out["problems"][0]


def test_level2_can_clear_a_soft_flag_and_a_partial_verdict_passes_with_a_warning():
    flagged = result(stmt("The ceiling is five million dollars, or $5 thousand thousand.", CEILING))
    full = fake(lambda fmt, kw: Level2Verdict(verdict="fully_supported", reason="same amount"))
    partly = fake(lambda fmt, kw: Level2Verdict(verdict="partly_supported", reason="wording differs"))
    assert verify(flagged, [CEILING], client=full)["passed"]
    out = verify(flagged, [CEILING], client=partly)
    assert out["passed"] and "partly_supported" in out["warnings"][0]


def test_equivalent_number_formats_are_not_flagged():
    assert numbers_in("$5 million") == numbers_in("5,000,000") == numbers_in("$5,000,000") == {5000000.0}
    ok = stmt("The award ceiling is $5 million.", CEILING)
    assert verify(result(ok), [CEILING], use_level2=False)["passed"]


def test_a_date_with_the_wrong_month_is_flagged():
    wrong = stmt("The application due date is March 11, 2027.", DUE)
    out = verify(result(wrong), [DUE], use_level2=False)
    assert not out["passed"] and "month" in out["problems"][0]
    assert verify(result(stmt("The application due date is February 11, 2027.", DUE)), [DUE], use_level2=False)["passed"]


@pytest.mark.parametrize("text", ["You should report any ill passenger.", "Your clinic must comply with this section.",
                                  "We recommend that pilots report promptly."])
def test_advice_and_applicability_language_fails(text):
    out = verify(result(stmt(text, PILOT, PILOT_CITED)), [PILOT], use_level2=False)
    assert not out["passed"] and any("advice or applicability" in p for p in out["problems"])


def test_uncited_statement_fails_but_not_stated_is_allowed():
    assert not verify(result({"text": "Something unsupported.", "citations": []}), [PILOT], use_level2=False)["passed"]
    assert verify(result({"text": "deadline: not stated in these sources", "citations": []}), [PILOT], use_level2=False)["passed"]


# ---- answer parsing -----------------------------------------------------------------------------
def test_passage_block_is_a_citable_document_with_the_label_as_title():
    b = passage_block(PILOT)
    assert b["type"] == "document" and b["citations"] == {"enabled": True} and b["title"] == PILOT["label"]
    assert b["source"]["data"].startswith("§ 70.11") and PILOT["text"] in b["source"]["data"]


def test_uncited_statements_are_dropped_and_formatting_fragments_ignored():
    segs = parse_response([block("The pilot shall report.", cit(1, "shall report")), block("\n\n- "),
                           block("An uncited claim."), block(NOT_ADDRESSED)], [SECTIONS[0], PILOT])
    statements, dropped, no_answer = build_statements(segs, "lookup")
    assert [s["text"] for s in statements] == ["The pilot shall report."]
    assert statements[0]["citations"][0]["section_id"] == "ecfr-42-70:70.11" and statements[0]["citations"][0]["passage_index"] == 1
    assert dropped == ["An uncited claim."] and no_answer is True


def test_summary_mode_parses_field_lines_and_merges_citations_across_blocks():
    blocks = [block("eligibility: ", ), block("States and tribes", cit(0, "States")), block("\ndeadline: "),
              block("February 11, 2027", cit(1, "due date")), block("\naward_amount: not stated in these sources\n"),
              block("required_documents: an invented list")]
    statements, dropped, _ = build_statements(parse_response(blocks, [CEILING, DUE]), "summary")
    by_field = {s["text"].split(":")[0]: s for s in statements}
    assert set(by_field) == {"eligibility", "deadline", "award_amount"} and SUMMARY_FIELDS[0] == "eligibility"
    assert by_field["deadline"]["citations"][0]["passage_index"] == 1 and not by_field["award_amount"]["citations"]
    assert dropped == ["required_documents: an invented list"]


def test_answer_call_shape_and_audit_log():
    client = fake(lambda kind, kw: [block("The pilot shall report.", cit(0, "shall report"))])
    out = answer("What must the pilot do?", "lookup", [PILOT], client=client)
    kind, kw = client.calls[0]
    assert kind == "create" and kw["model"] == "claude-sonnet-5-5" and kw["fallbacks"] == "default"
    assert "temperature" not in kw and "output_format" not in kw                 # citations + structured output conflict
    docs = [c for c in kw["messages"][0]["content"] if c["type"] == "document"]
    assert len(docs) == 1 and docs[0]["citations"]["enabled"] and out["statements"]
    log = json.loads(config.AUDIT_LOG_PATH.read_text().splitlines()[-1])
    assert log["question"] == "What must the pilot do?" and log["passage_ids"] == ["ecfr-42-70:70.11"] and log["step"] == "answer"


def test_retry_feedback_is_added_to_the_prompt():
    client = fake(lambda kind, kw: [block("ok", cit(0, "x"))])
    answer("q", "lookup", [PILOT], client=client, feedback=["statement 1: modal word class mismatch"])
    assert "failed these checks" in client.calls[0][1]["messages"][0]["content"][-1]["text"]


# ---- orchestrator -------------------------------------------------------------------------------
def pipeline(category, *answers):
    queue = list(answers)

    def script(kind, kw):
        if kind is Route:
            return Route(category=category, reason="test")
        if kind is Level2Verdict:
            return Level2Verdict(verdict="fully_supported", reason="ok")
        return queue.pop(0)
    return fake(script)


GOOD = [block("The pilot in command shall report as soon as practicable to the Director.", cit(0, PILOT_CITED))]
BAD = [block("The pilot in command may report to the Director.", cit(0, PILOT_CITED))]   # shall -> may


def creates(client):
    return [c for c in client.calls if c[0] == "create"]


def test_interpretive_questions_get_the_refusal_and_never_reach_the_answer_model(index):
    client = pipeline("interpretive")
    out = answer_question("Does Part 70 apply to my clinic?", client=client)
    assert out["status"] == "refused" and out["message"] == REFUSAL and 0 < len(out["passages"]) <= 3
    assert creates(client) == [] and "qualified person" in render_text(out)


def test_out_of_scope_gets_a_note_and_no_retrieval_or_answer(index):
    client = pipeline("out_of_scope")
    out = answer_question("What is the capital of France?", client=client)
    assert out["status"] == "out_of_scope" and out["passages"] == [] and creates(client) == []


def test_no_matching_passage_says_the_sources_do_not_address_it(index):
    out = answer_question("zzzzqqq", client=pipeline("lookup"))
    assert out["status"] == "not_addressed" and out["message"] == NOT_ADDRESSED


def test_the_model_saying_it_cannot_answer_is_reported_with_the_passages_shown(index):
    out = answer_question("What does section 70.11 say?", client=pipeline("lookup", [block(NOT_ADDRESSED)]))
    assert out["status"] == "not_addressed" and out["passages"]


def test_a_verified_answer_is_returned_with_citations(index):
    out = answer_question("What does section 70.11 say about reports by the pilot in command?", client=pipeline("lookup", GOOD))
    assert out["status"] == "answered" and out["attempts"] == 1 and out["statements"][0]["citations"]


def test_a_failed_check_gets_one_retry_then_passes(index):
    client = pipeline("lookup", BAD, GOOD)
    out = answer_question("What does section 70.11 say about reports by the pilot in command?", client=client)
    assert out["status"] == "answered" and out["attempts"] == 2 and len(creates(client)) == 2
    assert "failed these checks" in creates(client)[1][1]["messages"][0]["content"][-1]["text"]


def test_two_failures_withhold_the_answer_and_show_the_passages_instead(index):
    out = answer_question("What does section 70.11 say about reports by the pilot in command?", client=pipeline("lookup", BAD, BAD))
    assert out["status"] == "withheld" and out["message"] == NOT_ADDRESSED and out["statements"] == [] and out["passages"]
    assert "modal word" in out["problems"][0]


def test_summary_questions_default_to_funding_and_see_the_whole_notice(index):
    out = answer_question("What is the award ceiling for the cooperative agreement?", client=pipeline("summary", [block("award_amount: not stated in these sources")]))
    assert out["status"] == "answered"
    # the best match was one section of the notice; the model gets ALL of that notice's sections
    assert [p["id"] for p in out["passages"]] == ["gg-1:3", "gg-1:4"]
