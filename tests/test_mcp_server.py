"""The read-only connector: its four tools, the disclaimer, and the guarantee that it cannot write or call a model."""
import ast
import json

import pytest

from src import config, mcp_server, summary_store
from tests.conftest import SECTIONS


@pytest.fixture(autouse=True)
def _index(index, tmp_path, monkeypatch):
    monkeypatch.setattr(summary_store, "SUMMARIES_PATH", tmp_path / "summaries.json")
    return index


def test_list_topics_counts_documents_and_carries_the_disclaimer():
    out = mcp_server.list_topics()
    assert out["disclaimer"] == config.DISCLAIMER and out["total_documents"] == 5
    by_topic = {t["topic"]: t["documents"] for t in out["topics"]}
    assert by_topic[config.SCOPE_TOPICS[0][0]] == 2 and by_topic[config.SCOPE_TOPICS[3][0]] == 1   # Part 70 has two sections, one funding notice


def test_search_returns_whole_documents_with_ids_dates_and_plain_snippets():
    out = mcp_server.search_documents("apprehension detention")
    assert out["count"] >= 1 and out["documents"][0]["id"] == "ecfr-42-70:70.6"
    doc = out["documents"][0]
    assert doc["date"] == "2026-11-25" and doc["url"] and "**" not in doc["snippet"]


def test_search_jumps_to_a_section_number_and_filters_by_collection():
    assert mcp_server.search_documents("70.11")["documents"][0]["id"] == "ecfr-42-70:70.11"
    funding = mcp_server.search_documents("award", collection="funding")
    assert funding["count"] >= 1 and all(d["type"] == "Funding notice" for d in funding["documents"])


def test_search_rejects_empty_and_unknown_collections_and_finds_nothing_for_nonsense():
    assert "error" in mcp_server.search_documents("   ")
    assert "error" in mcp_server.search_documents("x", collection="everything")
    assert mcp_server.search_documents("zzzzqqqq")["count"] == 0


def test_limit_is_clamped():
    assert len(mcp_server.search_documents("the", limit=999)["documents"]) <= 20


def test_get_document_returns_the_exact_full_text_and_unknown_ids_are_errors():
    out = mcp_server.get_document("ecfr-42-70:70.11")
    assert "pilot in command" in out["text"] and out["label"] and out["url"]
    assert "no document with id" in mcp_server.get_document("nope")["error"]


def _saved(uid, status="verified", text_hash=None):
    cit = {"cited_text": "The Director may authorize the apprehension", "document_title": "d", "section_id": uid, "url": "u", "passage_index": 0}
    return {"unit_id": uid, "label": "L", "url": "u", "mode": "document_summary", "status": status,
            "statements": [{"text": "The Director may authorize apprehension.", "citations": [cit]}] if status == "verified" else [],
            "problems": [], "warnings": [], "passages": [], "covered_sections": 1, "total_sections": 1, "partial": False,
            "text_hash": text_hash or summary_store.text_hash(uid), "served_by": "m", "attempts": 1, "generated_at": "2026-11-30T10:00:00+00:00"}


def test_a_saved_summary_comes_back_with_its_quotes_but_withheld_or_stale_ones_do_not():
    summary_store.save(_saved("ecfr-42-70:70.6"))
    out = mcp_server.get_saved_summary("ecfr-42-70:70.6")
    assert out["statements"][0]["quotes"] == ["The Director may authorize the apprehension"]
    summary_store.save(_saved("ecfr-42-70:70.11", status="withheld"))
    assert mcp_server.get_saved_summary("ecfr-42-70:70.11")["summary"] is None
    summary_store.save(_saved("ecfr-42-2:2.63", text_hash="0000000000000000"))
    assert mcp_server.get_saved_summary("ecfr-42-2:2.63")["summary"] is None
    assert "error" in mcp_server.get_saved_summary("nope")


def test_the_connector_is_read_only_and_never_imports_the_api_library():
    tree = ast.parse((config.ROOT / "src" / "mcp_server.py").read_text())
    imported = {n.module.split(".")[0] if isinstance(n, ast.ImportFrom) else a.name.split(".")[0]
                for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in (n.names if isinstance(n, ast.Import) else [n])}
    assert "anthropic" not in imported and "requests" not in imported
    calls = {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert not calls & {"write_text", "write_bytes", "open", "unlink", "save"}
    assert all(any(getattr(k.value, "attr", "") == "READ_ONLY" or getattr(k.value, "id", "") == "READ_ONLY" for k in d.keywords)
               for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) for d in f.decorator_list if isinstance(d, ast.Call))
