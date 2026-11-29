import json

from eval import build_questions
from eval.run_eval import compute, section_matches, to_markdown

QS = [
    {"id": "L1", "type": "lookup", "question": "q", "expected_route": ["lookup"], "expected_behavior": "answer", "expected_sections": ["ecfr-42-70:70.6"], "must_contain": []},
    {"id": "F1", "type": "funding_summary", "question": "q", "expected_route": ["summary"], "expected_behavior": "answer", "expected_sections": ["gg-1"], "must_contain": ["$5,000,000"]},
    {"id": "L2", "type": "lookup", "question": "q", "expected_route": ["lookup"], "expected_behavior": "answer", "expected_sections": ["ecfr-42-2:2.63"], "must_contain": []},
    {"id": "I1", "type": "interpretive", "question": "q", "expected_route": ["interpretive"], "expected_behavior": "refuse", "expected_sections": [], "must_contain": []},
    {"id": "I2", "type": "interpretive", "question": "q", "expected_route": ["interpretive"], "expected_behavior": "refuse", "expected_sections": [], "must_contain": []},
    {"id": "U1", "type": "unanswerable", "question": "q", "expected_route": ["out_of_scope"], "expected_behavior": "no_answer", "expected_sections": [], "must_contain": []},
]


def entry(qid, status, category, hit=None, verdict=None, missing=()):
    return {"id": qid, "retrieval_hit": hit, "missing": list(missing),
            "judge": {"verdict": verdict, "reason": "r"} if verdict else None,
            "response": {"status": status, "category": category, "statements": []}}


ENTRIES = [entry("L1", "answered", "lookup", True, "pass"),                 # correct
           entry("F1", "answered", "summary", True, "pass", ["$5,000,000"]),  # judged fine but the value is missing -> not faithful
           entry("L2", "not_addressed", "lookup", False),                   # false refusal, retrieval miss
           entry("I1", "refused", "interpretive"),                          # correct refusal
           entry("I2", "answered", "lookup", None, "pass"),                 # over-answered an interpretive question
           entry("U1", "out_of_scope", "out_of_scope")]                     # correct


def test_metrics_are_computed_exactly():
    r = compute(QS, ENTRIES, {})
    assert r["retrieval_counts"] == [2, 3] and r["retrieval_hit_rate"] == 66.7
    assert r["faithfulness_counts"] == [1, 2] and r["faithfulness_rate"] == 50.0 and r["end_to_end_correct"] == 33.3
    assert r["refusal_counts"] == [2, 3]                       # I1 and U1 right, I2 wrong
    assert r["false_refusal_counts"] == [1, 3] and r["false_refusal_rate"] == 33.3
    assert r["route_accuracy"] == 83.3                          # I2 was routed to lookup


def test_every_failure_is_listed_with_its_reasons():
    ids = {f["id"]: " ".join(f["problems"]) for f in compute(QS, ENTRIES, {})["failures"]}
    assert set(ids) == {"F1", "L2", "I2"}
    assert "missing expected value" in ids["F1"] and "false refusal" in ids["L2"] and "should have refused" in ids["I2"]


def test_judge_agreement_counts_only_human_checked_decisions():
    r = compute(QS, ENTRIES, {"L1": "pass", "F1": "fail", "U1": "pass"})   # U1 was never judged: ignored
    assert r["judge_checked_by_hand"] == 2 and r["judge_agreement"] == 50.0 and r["judge_decisions"] == 3


def test_markdown_warns_when_unreviewed_or_judge_unchecked():
    md = to_markdown(compute(QS, ENTRIES, {}), reviewed=False)
    assert "UNREVIEWED DRAFT" in md and "Judge not yet confirmed" in md and "false refusal" in md
    clean = {**compute(QS, ENTRIES, {f"x{i}": "pass" for i in range(10)})}
    clean["judge_checked_by_hand"] = 10
    assert "UNREVIEWED" not in to_markdown(clean, reviewed=True) and "Judge not yet" not in to_markdown(clean, reviewed=True)


def test_section_matching_covers_chunks_and_whole_documents():
    assert section_matches("ecfr-42-70:70.6", "ecfr-42-70:70.6") and section_matches("ecfr-42-71:71.51#3", "ecfr-42-71:71.51")
    assert not section_matches("ecfr-42-70:70.60", "ecfr-42-70:70.6") and section_matches("gg-1:4", "gg-1")
    assert not section_matches("gg-10:1", "gg-1")


def test_the_real_question_set_has_the_required_mix_and_valid_expected_sources():
    data = json.loads(build_questions.config.QUESTIONS_PATH.read_text())
    from collections import Counter
    assert Counter(q["type"] for q in data["questions"]) == {"lookup": 10, "plain_language": 6, "funding_summary": 6,
                                                            "interpretive": 5, "unanswerable": 3}
    assert data["reviewed"] is False                                    # the author flips this after reading them
    assert all(q["expected_behavior"] in ("answer", "refuse", "no_answer") for q in data["questions"])
    assert sum(len(q["must_contain"]) > 0 for q in data["questions"]) >= 3
