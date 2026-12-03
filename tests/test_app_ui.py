"""Drives the real Streamlit script with Streamlit's AppTest (no browser, no API calls)."""
import re
import subprocess
import sys

import pytest
from streamlit.testing.v1 import AppTest

from src import config, summary_store

APP = str(config.ROOT / "app.py")
SECTION = "ecfr-42-70:70.6"


def fresh(monkeypatch, tmp_path, secrets=False):
    for key in ("ANTHROPIC_API_KEY", "APP_PASSWORD"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(summary_store, "SUMMARIES_PATH", tmp_path / "summaries.json")   # never touch the real saved summaries
    at = AppTest.from_file(APP, default_timeout=90)
    at.secrets["ANTHROPIC_API_KEY"] = ""    # blank both, so a developer's real .streamlit/secrets.toml can never leak into a test
    at.secrets["APP_PASSWORD"] = ""
    if secrets:
        at.secrets["ANTHROPIC_API_KEY"] = "test-key-not-real"
        at.secrets["APP_PASSWORD"] = "correct horse battery"
    return at


def go(at, page):
    at.sidebar.radio(key="page").set_value(page).run()
    return at


def saved_summary(uid=SECTION, text_hash=None, status="verified"):
    cit = {"cited_text": "The Director may authorize the apprehension", "document_title": "doc", "section_id": uid, "url": "u", "passage_index": 0}
    return {"unit_id": uid, "label": "42 CFR Part 70, § 70.6 test label", "url": "u", "mode": "document_summary", "status": status,
            "statements": [{"text": "The Director may authorize apprehension.", "citations": [cit]}] if status == "verified" else [],
            "problems": [], "warnings": [], "passages": [{"id": uid, "label": "L", "url": "u", "heading": "h", "text": "The Director may authorize the apprehension", "score": None}],
            "covered_sections": 1, "total_sections": 1, "partial": False, "text_hash": text_hash or summary_store.text_hash(uid),
            "served_by": "claude-sonnet-5-5", "attempts": 1, "generated_at": "2026-11-29T10:00:00+00:00"}


# ---- the public app -----------------------------------------------------------------------------
def test_the_app_opens_on_find_with_only_the_pages_that_work_here_and_the_banner(monkeypatch, tmp_path):
    at = fresh(monkeypatch, tmp_path).run()
    assert not at.exception and list(at.sidebar.radio(key="page").options) == ["Find", "Compare", "Digest", "Examples", "Evaluation", "About"]
    assert at.sidebar.radio(key="page").value == "Find" and any(config.DISCLAIMER in w.value for w in at.warning)
    assert [c.value for c in at.sidebar.caption if "Browse mode" in c.value] == ["Browse mode: everything here is free and no AI is called."]
    assert not at.sidebar.text_input                                                    # no password box without a key and password
    assert at.text_input(key="find_q").value == "" and any("Search is free and uses no AI" in c.value for c in at.caption)


def test_chat_is_a_page_only_when_a_key_and_a_password_are_configured(monkeypatch, tmp_path):
    at = fresh(monkeypatch, tmp_path, secrets=True).run()
    assert list(at.sidebar.radio(key="page").options) == ["Find", "Chat", "Compare", "Digest", "Examples", "Evaluation", "About"]


def test_searching_returns_whole_documents_and_no_button_that_would_do_nothing(monkeypatch, tmp_path):
    at = fresh(monkeypatch, tmp_path).run()
    at.text_input(key="find_q").set_value("quarantine").run()
    assert not at.exception
    assert any(re.search(r"\*\*\d+ documents\*\* match", m.value) for m in at.markdown)      # e.g. "**30 documents** match"
    labels = [b.label for b in at.button]
    assert sum(e.label == "Read the full text" for e in at.expander) >= 5
    assert "Summarize" not in labels and "Ask about this" not in labels               # no saved summaries here and no live features


def test_with_live_features_every_result_has_summarize_and_ask_buttons(monkeypatch, tmp_path):
    at = fresh(monkeypatch, tmp_path, secrets=True).run()
    at.text_input(key="find_q").set_value("quarantine").run()
    labels = [b.label for b in at.button]
    assert labels.count("Summarize") >= 5 and labels.count("Summarize") == labels.count("Ask about this")


def test_a_section_number_jumps_straight_to_that_section(monkeypatch, tmp_path):
    at = fresh(monkeypatch, tmp_path).run()
    at.text_input(key="find_q").set_value("70.6").run()
    first = at.markdown[next(i for i, m in enumerate(at.markdown) if "Exact section" in m.value)].value
    assert "§ 70.6 Apprehension and detention" in first


def test_no_matching_words_says_so_instead_of_showing_junk(monkeypatch, tmp_path):
    at = fresh(monkeypatch, tmp_path).run()
    at.text_input(key="find_q").set_value("zzzzqqqq").run()
    assert any("No documents contain those words" in i.value for i in at.info) and not any(b.label == "Summarize" for b in at.button)


def test_summarize_shows_a_saved_summary_with_no_api_key(monkeypatch, tmp_path):
    at = fresh(monkeypatch, tmp_path)
    summary_store.SUMMARIES_PATH.parent.mkdir(exist_ok=True)
    summary_store.save(saved_summary())
    at.run()
    at.text_input(key="find_q").set_value("70.6").run()
    next(b for b in at.button if b.label == "Summarize").click().run()
    assert not at.exception and any("Saved summary, generated 2026-11-29" in c.value for c in at.caption)
    assert any("The Director may authorize apprehension" in m.value for m in at.markdown)


def test_a_stale_saved_summary_is_never_shown_and_gets_no_button(monkeypatch, tmp_path):
    at = fresh(monkeypatch, tmp_path)
    summary_store.save(saved_summary(text_hash="0000000000000000"))             # written from different text
    at.run()
    at.text_input(key="find_q").set_value("70.6").run()
    assert any("Exact section" in m.value for m in at.markdown)
    assert not any(b.label == "Summarize" for b in at.button) and not any("Saved summary" in c.value for c in at.caption)


def test_only_documents_with_a_saved_summary_get_a_summarize_button_in_browse_mode(monkeypatch, tmp_path):
    at = fresh(monkeypatch, tmp_path)
    summary_store.save(saved_summary())                                         # one saved summary: section 70.6
    at.run()
    at.text_input(key="find_q").set_value("70.6").run()
    assert sum(e.label == "Read the full text" for e in at.expander) > 1         # several documents are listed...
    assert [b.label for b in at.button].count("Summarize") == 1                  # ...and only the one with a saved summary has the button
    assert "live_used" not in at.session_state                                   # nothing was spent


def test_with_live_features_a_document_without_a_saved_summary_asks_for_the_password_first(monkeypatch, tmp_path):
    at = fresh(monkeypatch, tmp_path, secrets=True).run()
    at.text_input(key="find_q").set_value("70.6").run()
    next(b for b in at.button if b.label == "Summarize").click().run()
    assert any("Unlock live features in the sidebar" in i.value for i in at.info)
    assert "live_used" not in at.session_state                    # nothing was spent: the budget counter was never touched


def test_ask_about_this_opens_chat_scoped_to_that_document(monkeypatch, tmp_path):
    at = fresh(monkeypatch, tmp_path, secrets=True).run()
    at.text_input(key="find_q").set_value("70.6").run()
    next(b for b in at.button if b.label == "Ask about this").click().run()
    assert at.sidebar.radio(key="page").value == "Chat" and SECTION in at.session_state["chat_docs"]
    assert any("Enter the password" in i.value for i in at.info)                  # locked until the password is entered


def test_examples_and_evaluation_pages_still_work(monkeypatch, tmp_path):
    at = go(fresh(monkeypatch, tmp_path).run(), "Examples")
    assert not at.exception and [t.label for t in at.tabs] == ["Policy", "Funding", "Refusals", "Not found"]
    at = go(at, "Evaluation")
    assert not at.exception and any("Unreviewed draft" in w.value for w in at.warning) and at.metric[0].label == "Retrieval hit rate"


# ---- live features: password, budget, chat ---------------------------------------------------------
def test_a_key_alone_does_not_unlock_anything(monkeypatch, tmp_path):
    at = fresh(monkeypatch, tmp_path)
    at.secrets["ANTHROPIC_API_KEY"] = "test-key-not-real"
    at.run()
    assert "Chat" not in at.sidebar.radio(key="page").options and not at.sidebar.text_input
    at.text_input(key="find_q").set_value("70.6").run()
    assert not any(b.label in ("Summarize", "Ask about this") for b in at.button)


def test_the_digest_page_shows_charts_and_offers_no_downloads(monkeypatch, tmp_path):
    at = go(fresh(monkeypatch, tmp_path).run(), "Digest")
    next(b for b in at.button if b.label == "Show charts").click().run()
    assert not at.exception and "130 documents" not in " ".join(m.value for m in at.markdown)   # no counts of things the page does not list
    assert any(c.value.startswith("As of ") and config.DISCLAIMER in c.value for c in at.caption)
    assert "download_button" not in {el.type for el in at.main}
    src = (config.ROOT / "app.py").read_text()
    assert "download_button" not in src and "to_pptx" not in src and "to_pdf" not in src


def test_with_key_and_password_chat_is_locked_until_the_right_password(monkeypatch, tmp_path):
    at = go(fresh(monkeypatch, tmp_path, secrets=True).run(), "Chat")
    assert any("Enter the password" in i.value for i in at.info) and not at.chat_input
    at.sidebar.text_input[0].set_value("wrong").run()
    assert any("Wrong password" in e.value for e in at.sidebar.error) and not at.chat_input
    at.sidebar.text_input[0].set_value("correct horse battery").run()
    assert at.chat_input and any("5 of 5 model requests left" in c.value for c in at.sidebar.caption)


def test_the_chat_page_lists_the_topics_it_can_help_with(monkeypatch, tmp_path):
    at = go(fresh(monkeypatch, tmp_path, secrets=True).run(), "Chat")
    at.sidebar.text_input[0].set_value("correct horse battery").run()
    note = next(c.value for c in at.caption if c.value.startswith("Topics I can help with"))
    assert all(label in note for label, _ in config.SCOPE_TOPICS) and "Anything else is outside what I can do" in note


def test_the_sixth_request_is_blocked(monkeypatch, tmp_path):
    at = go(fresh(monkeypatch, tmp_path, secrets=True).run(), "Chat")
    at.sidebar.text_input[0].set_value("correct horse battery").run()
    at.session_state["live_used"] = 5
    at.run()
    assert at.chat_input[0].disabled and any("limit reached" in e.value for e in at.error)
    assert any("0 of 5 model requests left" in c.value for c in at.sidebar.caption)


def test_a_chat_turn_is_shown_and_counted(monkeypatch, tmp_path):
    from src.chat import Chat

    def fake_ask(self, question, collection=None, scope_unit=None, *, client=None):
        resp = {"question": question, "category": "lookup", "reason": "test", "status": "refused", "message": "I can show you what these documents say...",
                "statements": [], "passages": [], "problems": [], "warnings": [], "standalone": "STANDALONE " + question}
        self.turns.append({"question": question, "standalone": resp["standalone"], "response": resp})
        return resp
    monkeypatch.setattr(Chat, "ask", fake_ask)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "placeholder-so-the-test-leaves-no-trace")
    at = go(fresh(monkeypatch, tmp_path, secrets=True).run(), "Chat")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "placeholder-so-the-test-leaves-no-trace")
    at.sidebar.text_input[0].set_value("correct horse battery").run()
    at.chat_input[0].set_value("and what about 70.7?").run()
    assert not at.exception and at.session_state["live_used"] == 1
    assert [m.name for m in at.chat_message] == ["user", "assistant"] and any("Searched for: STANDALONE" in c.value for c in at.caption)
    assert any("4 of 5 model requests left" in c.value for c in at.sidebar.caption)


# ---- the public app must not need the API library -----------------------------------------------------
def test_browsing_the_public_app_never_imports_the_api_library():
    code = ("from streamlit.testing.v1 import AppTest; import sys, os\n"
            "for k in ('ANTHROPIC_API_KEY','APP_PASSWORD'): os.environ.pop(k, None)\n"
            f"at = AppTest.from_file({APP!r}, default_timeout=90).run()\n"
            "at.text_input(key='find_q').set_value('quarantine').run()\n"
            "print('EXC', len(at.exception), 'ANTHROPIC', 'anthropic' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=180, cwd=config.ROOT).stdout
    assert "EXC 0 ANTHROPIC False" in out
