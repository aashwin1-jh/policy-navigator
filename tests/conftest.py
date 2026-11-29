"""Shared test helpers: a tiny index, a scripted fake Claude client, and citation block builders."""
import json
from types import SimpleNamespace

import pytest

from src import config
from src.split import make_label


def section(sid, collection, source_type, title, heading, text, date="2026-11-25", url="https://example.gov/x"):
    sec = {"id": sid, "doc_id": sid.split(":")[0], "collection": collection, "source_type": source_type,
           "title": title, "heading": heading, "date": date, "url": url, "text": text}
    sec["label"] = make_label(sec)
    return sec


SECTIONS = [
    section("ecfr-42-70:70.6", "policy", "ecfr", "42 CFR Part 70 - Interstate Quarantine",
            "§ 70.6 Apprehension and detention of persons with quarantinable communicable diseases.",
            "(a) The Director may authorize the apprehension, medical examination, quarantine, isolation, or "
            "conditional release of any individual for the purpose of preventing the spread of quarantinable "
            "communicable diseases."),
    section("ecfr-42-70:70.11", "policy", "ecfr", "42 CFR Part 70 - Interstate Quarantine",
            "§ 70.11 Report of death or illness onboard aircraft operated by an airline.",
            "(a) The pilot in command of an aircraft operated by an airline shall report as soon as practicable to "
            "the Director the occurrence onboard of any death or ill person among passengers or crew."),
    section("ecfr-42-2:2.63", "policy", "ecfr", "42 CFR Part 2 - Confidentiality Of Substance Use Disorder Patient Records",
            "§ 2.63 Confidential communications.",
            "(a) A court order under the regulations in this part may authorize disclosure of confidential "
            "communications made by a patient to a part 2 program only if the disclosure is necessary to protect "
            "against a threat to life."),
    section("gg-1:3", "funding", "funding_notice", "Public Health Crisis Response Cooperative Agreement",
            "Award information",
            "Estimated total program funding: $500,000,000\nAward ceiling: $5,000,000\nAward floor: $50,000\n"
            "Expected number of awards: 113", date="2022-01-13"),
    section("gg-1:4", "funding", "funding_notice", "Public Health Crisis Response Cooperative Agreement",
            "Key dates", "Posted date: January 13, 2022\nApplication due date: February 11, 2027", date="2022-01-13"),
    section("fr-2026-1:1", "policy", "federal_register", "Meeting of the Advisory Council for the Elimination of Tuberculosis",
            "SUMMARY", "The Advisory Council for the Elimination of Tuberculosis will meet on December 3, 2026."),
]


@pytest.fixture(autouse=True)
def tmp_output(tmp_path, monkeypatch):
    """Every test writes its audit log to a temp folder, never to the real data/."""
    out = tmp_path / "output"
    monkeypatch.setattr(config, "OUTPUT_DIR", out)
    monkeypatch.setattr(config, "AUDIT_LOG_PATH", out / "audit_log.jsonl")
    return out


@pytest.fixture
def index(tmp_path, monkeypatch):
    """A small index file the retriever reads."""
    path = tmp_path / "sections.jsonl"
    path.write_text("\n".join(json.dumps(s) for s in SECTIONS))
    monkeypatch.setattr(config, "INDEX_PATH", path)
    return SECTIONS


def cit(doc_index, cited_text, title="doc"):
    return SimpleNamespace(type="char_location", cited_text=cited_text, document_index=doc_index,
                           document_title=title, start_char_index=0, end_char_index=len(cited_text))


def block(text, *citations):
    return SimpleNamespace(type="text", text=text, citations=list(citations) or None)


class FakeClient:
    """Stands in for anthropic.Anthropic. `script(kind, kwargs)`: for structured calls `kind` is the
    pydantic model and it returns the parsed object; for cited calls `kind` is 'cited' and it
    returns a list of text blocks."""

    def __init__(self, script, served_model=None):
        self.calls, self.served_model = [], served_model
        self.messages = SimpleNamespace(parse=self._parse, create=self._create)
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse, create=self._create))

    def _resp(self, kw, **extra):
        return SimpleNamespace(stop_reason="end_turn", model=self.served_model or kw["model"],
                               usage=SimpleNamespace(input_tokens=100, output_tokens=50), _request_id="req_fake", **extra)

    def _parse(self, **kw):
        self.calls.append(("parse", kw))
        return self._resp(kw, parsed_output=self.script(kw["output_format"], kw))

    def _create(self, **kw):
        self.calls.append(("create", kw))
        return self._resp(kw, content=self.script("cited", kw))

    script = None


def fake(script, served_model=None):
    client = FakeClient(script, served_model)
    client.script = script
    return client
