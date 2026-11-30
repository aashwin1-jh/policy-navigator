import os

import pytest

from src.retrieve import search, tokenize
from src.router import CATEGORIES, SYSTEM_PROMPT, Route, route
from tests.conftest import fake


def test_tokenizer_keeps_section_numbers_whole_and_adds_the_part_number():
    assert tokenize("42 CFR 70.6") == ["42", "cfr", "70.6", "70"]
    assert tokenize("What is the award limit?") == ["award", "limit"]


def test_light_stemming_matches_word_forms_but_leaves_numbers_and_short_words():
    from src.retrieve import stem
    assert stem("reported") == stem("reports") == stem("reporting") == "report"
    assert stem("agencies") == "agency" and stem("complaints") == "complaint"
    assert stem("70.6") == "70.6" and stem("act") == "act" and stem("part") == "part"   # numbers and short words untouched


def top_ids(q, collection=None, k=5):
    return [s["id"] for s in search(q, collection, k)]


def test_three_known_questions_return_the_right_section_in_the_top_5(index):
    assert "ecfr-42-70:70.6" in top_ids("What does 42 CFR 70.6 say about apprehension and detention?")
    assert "ecfr-42-2:2.63" in top_ids("When may a court order authorize disclosure of confidential communications?")
    assert "gg-1:3" in top_ids("What is the award ceiling for the Public Health Crisis Response Cooperative Agreement?")


def test_part_number_in_a_question_finds_that_parts_sections_first(index):
    ids = top_ids("Part 70 requirements", k=3)
    assert ids[0].startswith("ecfr-42-70:") and ids[1].startswith("ecfr-42-70:")


def test_collection_filter_and_empty_queries(index):
    assert all(s["collection"] == "funding" for s in search("program", "funding"))
    assert search("the of and") == [] and search("zzzzqqq") == []


def test_sections_without_any_query_word_are_never_returned(index):
    ids = top_ids("tuberculosis")                       # the word appears in one section only
    assert ids == ["fr-2026-1:1"]
    # 'quarantine' is in Part 70's title, so both Part 70 sections qualify, plus the one tuberculosis notice; nothing else
    assert set(top_ids("tuberculosis quarantine")) == {"fr-2026-1:1", "ecfr-42-70:70.6", "ecfr-42-70:70.11"}


def test_every_result_carries_label_url_and_score(index):
    first = search("quarantine detention", k=1)[0]
    assert first["label"].startswith("42 CFR Part 70") and first["url"] and first["score"] > 0


# ---- router ------------------------------------------------------------------------------------
def test_router_prompt_has_12_examples_including_3_interpretive():
    examples = [ln for ln in SYSTEM_PROMPT.splitlines() if " -> " in ln]
    assert len(examples) >= 12 and sum(ln.endswith("interpretive") for ln in examples) >= 3
    assert set(CATEGORIES) == {"lookup", "plain_language", "summary", "interpretive", "out_of_scope"}


def test_router_uses_the_fast_model_and_returns_category_and_reason():
    client = fake(lambda fmt, kw: Route(category="interpretive", reason="asks about applicability"))
    out = route("Does this apply to my clinic?", client=client)
    assert out == {"category": "interpretive", "reason": "asks about applicability"}
    assert client.calls[0][1]["model"] == "claude-haiku-5-5" and "fallbacks" not in client.calls[0][1]


LABELED = [  # 20 questions the author can edit; used by the live test below
    ("What does 42 CFR 70.4 say about reporting disease?", "lookup"),
    ("What does section 2.12 say about applicability of Part 2?", "lookup"),
    ("According to 71.21, who must report an illness on a ship?", "lookup"),
    ("What does the Federal Register notice on West Nile virus ask for?", "lookup"),
    ("Rewrite 42 CFR 70.5 in plain language.", "plain_language"),
    ("Explain section 2.63 in simple words.", "plain_language"),
    ("Put the penalties in section 70.18 in everyday language.", "plain_language"),
    ("What is the application deadline in the HEAL notice?", "summary"),
    ("What is the award ceiling and who is eligible for the Vet-LIRN grants?", "summary"),
    ("Summarize the key dates and required documents for this funding opportunity.", "summary"),
    ("Does this regulation apply to my clinic?", "interpretive"),
    ("Are we compliant if we only report some cases?", "interpretive"),
    ("Should we apply for this grant?", "interpretive"),
    ("What should our airline do if a passenger is coughing?", "interpretive"),
    ("Is my lab required to follow Part 2?", "interpretive"),
    ("Can we ignore section 71.51 since we only ship cats?", "interpretive"),
    ("What will the quarantine rule say next year?", "out_of_scope"),
    ("What is the capital of France?", "out_of_scope"),
    ("Who will win the next election?", "out_of_scope"),
    ("Write me a poem about the sea.", "out_of_scope"),
]


@pytest.mark.skipif(not os.getenv("RUN_LIVE"), reason="live test: set RUN_LIVE=1 (spends a few cents)")
def test_live_router_classifies_at_least_18_of_20_and_catches_every_interpretive_example():
    from src.llm import get_client
    client, wrong = get_client(), []
    for question, expected in LABELED:
        got = route(question, client=client)["category"]
        if got != expected:
            wrong.append((question, expected, got))
    assert len(LABELED) - len(wrong) >= 18, wrong
    assert not [w for w in wrong if w[1] == "interpretive"], wrong
