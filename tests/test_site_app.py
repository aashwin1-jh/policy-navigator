import json

from src import build_site, config, live_gate
from src.render import answer_markdown, page_html, response_html, shown_passages, status_label
from tests.conftest import SECTIONS

PASSAGE = {"id": SECTIONS[3]["id"], "label": SECTIONS[3]["label"], "url": "https://example.gov/x", "heading": "Award information",
           "text": "Award ceiling: $5,000,000\nAward floor: $50,000", "score": 1.0}
ANSWERED = {"question": "q", "category": "summary", "reason": "asks for award facts", "status": "answered", "message": "", "problems": [], "warnings": [],
            "passages": [PASSAGE, {**PASSAGE, "id": "other", "label": "Other doc"}],
            "statements": [{"text": "award_amount: ceiling $5,000,000 and floor $50,000",
                            "citations": [{"cited_text": "Award ceiling: $5,000,000", "document_title": PASSAGE["label"], "section_id": PASSAGE["id"],
                                           "url": "u", "passage_index": 0}]}]}
REFUSED = {**ANSWERED, "status": "refused", "category": "interpretive", "statements": [], "message": "I can show you what these documents say...",
           "passages": [PASSAGE, PASSAGE, PASSAGE, PASSAGE]}


def test_dollar_signs_are_escaped_so_markdown_does_not_render_math():
    md = answer_markdown(ANSWERED)
    assert "\\$5,000,000" in md and "$5,000,000" not in md.replace("\\$", "")


def test_only_cited_passages_are_shown_for_answers_and_top_three_otherwise():
    assert [p["id"] for p in shown_passages(ANSWERED)] == [PASSAGE["id"]]
    assert len(shown_passages(REFUSED)) == 3
    assert status_label(REFUSED).startswith("Declined to interpret")


def test_html_escapes_document_text_and_shows_answer_beside_the_source():
    evil = {**ANSWERED, "statements": [{"text": "<script>alert(1)</script>", "citations": ANSWERED["statements"][0]["citations"]}]}
    html = response_html(evil)
    assert "<script>" not in html and "&lt;script&gt;" in html
    assert 'class="left"' in html and 'class="right"' in html and "Original source text" in html and "Award ceiling" in html


def test_static_page_is_one_file_with_banner_viewport_and_no_external_resources():
    examples = [{"id": "L01", "group": "Policy", "question": "What is <b>this</b>?", "response": ANSWERED},
                {"id": "I01", "group": "Refusals", "question": "Does it apply to me?", "response": REFUSED}]
    page = page_html(examples)
    assert config.STATIC_DISCLAIMER in page and 'name="viewport"' in page and "&lt;b&gt;" in page
    assert "http://" not in page.replace("https://example.gov", "") and "<script" not in page and "<link" not in page
    assert page.count('class="example"') == 2


def test_build_examples_reuses_the_evaluated_responses(tmp_path, monkeypatch):
    qs = {"questions": [{"id": qid, "question": f"question {qid}"} for qid, _ in build_site.CHOSEN]}
    (tmp_path / "q.json").write_text(json.dumps(qs))
    (tmp_path / "r.json").write_text(json.dumps([{"id": qid, "response": {**ANSWERED, "question": qid}} for qid, _ in build_site.CHOSEN]))
    monkeypatch.setattr(config, "QUESTIONS_PATH", tmp_path / "q.json")
    monkeypatch.setattr(build_site, "RESPONSES", tmp_path / "r.json")
    out = build_site.build_examples()
    assert [e["group"] for e in out].count("Policy") == 4 and [e["group"] for e in out].count("Funding") == 3
    assert [e["group"] for e in out].count("Refusals") == 2 and [e["group"] for e in out].count("Not found") == 1
    assert out[0]["response"]["question"] == "L01"          # reused, not re-run


# ---- live-mode safeguards ----------------------------------------------------------------------
def test_live_mode_needs_both_a_key_and_a_password(monkeypatch):
    for k in ("ANTHROPIC_API_KEY", "APP_PASSWORD"):
        monkeypatch.delenv(k, raising=False)
    assert not live_gate.live_available({})                                   # nothing configured: browse only
    assert not live_gate.live_available({"ANTHROPIC_API_KEY": "k"})            # key without a password: still off
    assert not live_gate.live_available({"APP_PASSWORD": "p"})
    assert live_gate.live_available({"ANTHROPIC_API_KEY": "k", "APP_PASSWORD": "p"})
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    assert live_gate.live_available({"APP_PASSWORD": "p"})                    # environment counts too


def test_password_check_never_accepts_when_none_is_configured(monkeypatch):
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    assert not live_gate.password_ok("", {}) and not live_gate.password_ok("anything", {})
    assert live_gate.password_ok("long phrase", {"APP_PASSWORD": "long phrase"})
    assert not live_gate.password_ok("long phrasE", {"APP_PASSWORD": "long phrase"})


def test_the_sixth_live_question_is_blocked():
    assert [live_gate.remaining(n) for n in range(7)] == [5, 4, 3, 2, 1, 0, 0] and live_gate.MAX_LIVE_QUESTIONS == 5


def test_secrets_lookup_survives_a_missing_secrets_file(monkeypatch):
    class NoSecrets:
        def __getitem__(self, key):
            raise FileNotFoundError("no secrets.toml")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert live_gate.lookup("ANTHROPIC_API_KEY", NoSecrets()) == ""              # no file, no env: empty, no crash
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-env")
    assert live_gate.lookup("ANTHROPIC_API_KEY", NoSecrets()) == "from-env"       # falls back to the environment
