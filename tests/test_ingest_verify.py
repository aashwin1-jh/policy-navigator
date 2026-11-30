import json
from types import SimpleNamespace

import pytest
import requests

from src import ingest_fr


def metas(agency, n):
    return [{"document_number": f"{agency[:3]}-{i}", "title": f"Doc {i}", "publication_date": "2026-11-01",
             "html_url": "https://x", "type": "Notice", "raw_text_url": f"https://x/{agency[:3]}-{i}.txt", "abstract": None}
            for i in range(n)]


@pytest.fixture
def raw(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest_fr, "OUT_DIR", tmp_path / "fr")
    monkeypatch.setattr(ingest_fr.time, "sleep", lambda s: None)
    return tmp_path / "fr"


def stub(monkeypatch, listing, failing=()):
    monkeypatch.setattr(ingest_fr, "list_documents", lambda agency, n: listing[agency][:n])

    def get(url, timeout):
        if any(f in url for f in failing):
            raise requests.ConnectionError("boom")
        return SimpleNamespace(text="<pre>Body text here.</pre>", raise_for_status=lambda: None)
    monkeypatch.setattr(ingest_fr.requests, "get", get)


def test_a_complete_run_reports_per_agency_counts(raw, monkeypatch, capsys):
    stub(monkeypatch, {"cdc": metas("cdc", 4), "hrsa": metas("hrsa", 4)})
    counts = ingest_fr.fetch(8, ["cdc", "hrsa"])
    assert counts == {"cdc": {"wanted": 4, "ok": 4}, "hrsa": {"wanted": 4, "ok": 4}} and len(list(raw.glob("*.json"))) == 8
    assert "cdc: 4 / 4" in capsys.readouterr().out


def test_one_failed_document_does_not_stop_the_rest_but_the_run_exits_with_an_error(raw, monkeypatch, capsys):
    stub(monkeypatch, {"cdc": metas("cdc", 3), "hrsa": metas("hrsa", 3)}, failing=["hrs-1"])
    with pytest.raises(SystemExit) as err:
        ingest_fr.fetch(6, ["cdc", "hrsa"])
    assert "INCOMPLETE" in str(err.value) and "hrs-1" in str(err.value)
    assert len(list(raw.glob("*.json"))) == 5                 # the other five were still saved
    assert "hrsa: 2 / 3" in capsys.readouterr().out


def test_rerunning_after_a_failure_skips_what_is_saved_and_completes(raw, monkeypatch):
    listing = {"cdc": metas("cdc", 3)}
    stub(monkeypatch, listing, failing=["cdc-2"])
    with pytest.raises(SystemExit):
        ingest_fr.fetch(3, ["cdc"])
    stub(monkeypatch, listing)                                 # network is back
    assert ingest_fr.fetch(3, ["cdc"]) == {"cdc": {"wanted": 3, "ok": 3}}
    assert len(list(raw.glob("*.json"))) == 3 and json.loads((raw / "cdc-2.json").read_text())["id"] == "fr-cdc-2"
