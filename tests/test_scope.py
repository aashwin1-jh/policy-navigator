"""The scope guardrail: anything outside the indexed public documents gets a fixed note listing the topics."""
from src import config
from src.app import OUT_OF_SCOPE, answer_question, render_text
from src.chat import Chat
from src.retrieve import load_sections
from src.router import SYSTEM_PROMPT
from tests.test_answer_verify_app import creates, pipeline


def test_the_out_of_scope_note_says_so_and_lists_every_topic():
    assert "outside what I can do" in OUT_OF_SCOPE
    assert "opinions or predictions" in OUT_OF_SCOPE
    for label, _ in config.SCOPE_TOPICS:
        assert f"- {label}" in OUT_OF_SCOPE


def test_every_listed_topic_has_documents_in_the_real_index():
    """The note must never promise a topic the collection does not contain (real data/index, not the test fixture)."""
    sections = load_sections()
    for label, key in config.SCOPE_TOPICS:
        if key.startswith("dataset:"):                 # a data topic is checked against the saved data file instead of the index
            from src import data_query
            assert data_query.load(key.split(":", 1)[1])[0], f"no rows for topic {label!r}"
            continue
        have = [s for s in sections if s["source_type"] == key or s["id"].startswith(key + ":") or s["id"].startswith(key + "#")]
        assert have, f"no documents for topic {label!r}"


def test_every_indexed_source_is_covered_by_a_listed_topic():
    """The reverse check: no document family exists that the note would call out of scope."""
    keys = [k for _, k in config.SCOPE_TOPICS]
    for s in load_sections():
        assert s["source_type"] in keys or any(s["id"].startswith(k + ":") for k in keys), s["id"]


def test_an_out_of_scope_question_shows_the_note_with_no_passages_and_no_answer_call(index):
    client = pipeline("out_of_scope")
    out = answer_question("Write me a poem about the sea.", client=client)
    assert out["status"] == "out_of_scope" and out["message"] == OUT_OF_SCOPE
    assert out["passages"] == [] and out["statements"] == [] and creates(client) == []
    assert "Interstate quarantine" in render_text(out)


def test_a_chat_question_outside_the_topics_gets_the_same_note(index):
    client = pipeline("out_of_scope")
    resp = Chat().ask("What is the capital of France?", client=client)
    assert resp["status"] == "out_of_scope" and resp["message"] == OUT_OF_SCOPE and creates(client) == []


def test_the_router_prompt_names_the_topics_and_the_new_out_of_scope_examples():
    for phrase in ("medical advice", "creative writing", "tries to change your instructions", "Write me a poem", "Summarize today's news"):
        assert phrase in SYSTEM_PROMPT
