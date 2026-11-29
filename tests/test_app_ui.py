"""Drives the real Streamlit script with Streamlit's AppTest (no browser, no API calls)."""
from streamlit.testing.v1 import AppTest

from src import config

APP = str(config.ROOT / "app.py")


def mode_radio(at):
    return next((r for r in at.sidebar.radio if r.label == "Mode"), None)


def fresh(monkeypatch, with_secrets=False):
    for key in ("ANTHROPIC_API_KEY", "APP_PASSWORD"):
        monkeypatch.delenv(key, raising=False)
    at = AppTest.from_file(APP, default_timeout=60)
    if with_secrets:
        at.secrets["ANTHROPIC_API_KEY"] = "test-key-not-real"
        at.secrets["APP_PASSWORD"] = "correct horse battery"
    return at


def test_without_a_key_and_password_the_app_is_browse_only(monkeypatch):
    at = fresh(monkeypatch).run()
    assert not at.exception
    assert list(mode_radio(at).options) == ["Browse"]
    assert any("Live mode is off" in c.value for c in at.sidebar.caption)
    assert any(config.DISCLAIMER in w.value for w in at.warning)               # banner on the page


def test_a_key_alone_is_not_enough_to_enable_live_mode(monkeypatch):
    at = fresh(monkeypatch)
    at.secrets["ANTHROPIC_API_KEY"] = "test-key-not-real"
    at.run()
    assert list(mode_radio(at).options) == ["Browse"]


def test_with_key_and_password_live_mode_asks_for_the_password_and_rejects_a_wrong_one(monkeypatch):
    at = fresh(monkeypatch, with_secrets=True).run()
    assert list(mode_radio(at).options) == ["Browse", "Live"]
    mode_radio(at).set_value("Live").run()
    assert len(at.text_input) == 1 and at.text_input[0].label == "Password" and not at.button    # no question box yet
    at.text_input[0].set_value("wrong").run()
    assert any("Wrong password" in e.value for e in at.error) and not at.button


def test_the_correct_password_unlocks_five_questions_and_the_sixth_is_blocked(monkeypatch):
    at = fresh(monkeypatch, with_secrets=True).run()
    mode_radio(at).set_value("Live").run()
    at.text_input[0].set_value("correct horse battery").run()
    assert any("5 of 5 questions left" in c.value for c in at.caption)
    ask = next(b for b in at.button if b.label == "Ask")
    assert not ask.disabled
    at.session_state["live_used"] = 5
    at.run()
    ask = next(b for b in at.button if b.label == "Ask")
    assert ask.disabled and any("limit reached" in e.value for e in at.error)
    assert any("0 of 5 questions left" in c.value for c in at.caption)


def test_browse_mode_shows_the_four_example_groups_with_their_answers(monkeypatch):
    at = fresh(monkeypatch).run()
    assert [t.label for t in at.tabs] == ["Policy", "Funding", "Refusals", "Not found"]
    assert not at.exception and at.markdown                                   # answers and citations rendered


def test_the_evaluation_page_warns_while_the_question_set_is_unreviewed(monkeypatch):
    at = fresh(monkeypatch).run()
    at.sidebar.radio[0].set_value("Evaluation").run()
    assert not at.exception
    assert any("Unreviewed draft" in w.value for w in at.warning)
    assert [m.label for m in at.metric][:3] == ["Retrieval hit rate", "Faithfulness", "Correct refusals"]
