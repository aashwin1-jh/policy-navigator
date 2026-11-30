"""A read-only MCP connector so Claude can search and read the Navigator's public documents directly.

Four tools: list_topics, search_documents, get_document, get_saved_summary. It reads the saved index
(data/index/sections.jsonl) and data/summaries.json only: no model calls, no network, no API key, no writing.
Every answer carries the disclaimer.

Run (stdio):   python src/mcp_server.py      (works from any folder)
Register:      see README "Connector (MCP) and topic-review skill".
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # lets `python /full/path/src/mcp_server.py` find the src package
    sys.path.insert(0, str(ROOT))

from mcp.server.mcpserver import MCPServer  # noqa: E402  (mcp 2.x; FastMCP was renamed)
from mcp_types import ToolAnnotations  # noqa: E402

from src import config, find  # noqa: E402
from src.summary_store import get_cached  # noqa: E402

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)
server = MCPServer(
    name="public-health-navigator",
    instructions=("Read-only access to a small collection of public U.S. health documents: 42 CFR Parts 2, 70 and 71, "
                  "CDC and HRSA Federal Register notices, and HHS funding notices. Restate what the documents say and "
                  "quote them; never interpret, advise, predict, or use outside knowledge. If a question is outside "
                  "the topics from list_topics, say it is outside what you can do."),
)


def _wrap(**payload) -> dict:
    """Every answer carries the disclaimer."""
    return {"disclaimer": config.DISCLAIMER, **payload}


@server.tool(annotations=READ_ONLY)
def list_topics() -> dict:
    """The topics this collection covers, with how many documents each has. Anything else is out of scope."""
    units, _ = find.load_units()
    topics = []
    for label, key in config.SCOPE_TOPICS:
        n = sum(1 for u in units.values() if u["source_type"] == key or u["id"].startswith(key + ":"))
        topics.append({"topic": label, "documents": n})
    return _wrap(topics=topics, total_documents=len(units))


@server.tool(annotations=READ_ONLY)
def search_documents(query: str, collection: str = "", limit: int = 8) -> dict:
    """Keyword search. Returns whole documents (an eCFR section, a Federal Register notice or a funding notice),
    best match first, with a short snippet. A section number such as "70.6" jumps to that section.
    collection: "" (all), "policy" or "funding". limit: 1 to 20."""
    if not query.strip():
        return _wrap(error="query is empty")
    if collection not in ("", "policy", "funding"):
        return _wrap(error='collection must be "", "policy" or "funding"')
    hits = find.find(query, collection or None, limit=max(1, min(limit, 20)))
    return _wrap(query=query, count=len(hits), documents=[
        {"id": h["id"], "label": h["label"], "type": h["source_name"], "date": h["date"], "url": h["url"],
         "words": h["words"], "best_match": h["match_heading"], "snippet": h["snippet"].replace("**", "")} for h in hits])


@server.tool(annotations=READ_ONLY)
def get_document(document_id: str) -> dict:
    """The full text of one document, with its label, date and source URL. Quote it exactly when citing."""
    units, _ = find.load_units()
    unit = units.get(document_id)
    if unit is None:
        return _wrap(error=f"no document with id {document_id!r}; use search_documents to find ids")
    return _wrap(id=document_id, label=unit["label"], type=unit["source_name"], date=unit["date"], url=unit["url"],
                 words=unit["words"], text=find.unit_text(document_id))


@server.tool(annotations=READ_ONLY)
def get_saved_summary(document_id: str) -> dict:
    """The saved, verified summary of one document (each statement with its exact source quote), if one exists and
    the document text has not changed since. Does not create summaries."""
    units, _ = find.load_units()
    if document_id not in units:
        return _wrap(error=f"no document with id {document_id!r}; use search_documents to find ids")
    saved = get_cached(document_id)
    if saved is None or saved["status"] != "verified":
        return _wrap(id=document_id, summary=None, note="no verified saved summary; read the document with get_document")
    return _wrap(id=document_id, label=saved["label"], generated_at=saved["generated_at"], partial=saved["partial"],
                 warnings=saved["warnings"],
                 statements=[{"text": s["text"], "quotes": [c["cited_text"] for c in s["citations"]]} for s in saved["statements"]])


if __name__ == "__main__":
    server.run()  # stdio transport
