"""The Find page's logic: search that returns whole DOCUMENTS (not slices), exact section jump,
snippets with the matching words highlighted, and the full text of a document.

Plain code, no model call: free, so it is safe on the public app.
A "document" (unit) is an eCFR section, a Federal Register notice or a funding notice.
"""
import re

from src import config
from src.retrieve import STOPWORDS, load_sections, search, stem
from src.split import make_label

SOURCE_NAMES = {"ecfr": "eCFR section", "federal_register": "Federal Register document", "funding_notice": "Funding notice"}
SECTION_NUMBER = re.compile(r"(?<![\d.])(\d{1,3}\.\d{1,3})(?![\d.])")
_cache = {}


def unit_key(sec: dict) -> str:
    """eCFR chunks ('...#3') belong to their section; notices are whole documents."""
    return sec["id"].split("#")[0] if sec["source_type"] == "ecfr" else sec["doc_id"]


def unit_of_section_id(section_id: str) -> str:
    """The document id for a section id (a citation's `section_id`): chunks '...#3' map to their eCFR section."""
    return section_id.split("#")[0] if section_id.startswith("ecfr-") else section_id.split(":")[0]


def load_units() -> tuple:
    """({unit id: unit dict}, {unit id: [sections in reading order]}), rebuilt when the index changes."""
    key = (str(config.INDEX_PATH), config.INDEX_PATH.stat().st_mtime)
    if _cache.get("key") != key:
        grouped = {}
        for sec in load_sections():
            grouped.setdefault(unit_key(sec), []).append(sec)
        units = {}
        for uid, secs in grouped.items():
            first = secs[0]
            heading = re.sub(r"\s*\(part \d+ of \d+\)$", "", first["heading"]) if first["source_type"] == "ecfr" else ""
            base = {**first, "heading": heading} if heading else first
            units[uid] = {
                "id": uid, "title": first["title"], "heading": heading, "source_type": first["source_type"],
                "source_name": SOURCE_NAMES[first["source_type"]], "collection": first["collection"], "date": first["date"],
                "url": first["url"], "words": sum(len(s["text"].split()) for s in secs), "section_count": len(secs),
                "number": uid.split(":")[1] if first["source_type"] == "ecfr" else "",
                "label": make_label(base) if heading else f"{first['title']} ({SOURCE_NAMES[first['source_type']]}, {first['date'] or 'undated'})",
            }
        _cache.update(key=key, units=units, grouped=grouped)
    return _cache["units"], _cache["grouped"]


def unit_text(uid: str) -> str:
    """The whole document in reading order, each section under its heading."""
    _, grouped = load_units()
    return "\n\n".join(f"{s['heading']}\n{s['text']}" for s in grouped[uid])


def unit_body(uid: str) -> str:
    """The document's text without the heading lines (what paragraph-level citations are located in)."""
    _, grouped = load_units()
    return "\n\n".join(s["text"] for s in grouped.get(uid, []))


def jump_to_section(query: str) -> list:
    """Documents whose eCFR section number appears in the query ('70.6', '§ 70.6', '42 CFR 70.6')."""
    m = SECTION_NUMBER.search(query)
    if not m:
        return []
    units, _ = load_units()
    return [u for u in units.values() if u["source_type"] == "ecfr" and u["number"] == m.group(1)]


def terms(query: str) -> list:
    """The query words worth highlighting (no stopwords, no tiny words)."""
    return [w for w in re.findall(r"[A-Za-z]{3,}|\d+(?:\.\d+)*", query) if w.lower() not in STOPWORDS]


def highlight(text: str, query: str) -> str:
    """Wrap matching words (any ending: 'report' also marks 'reported') in **bold** for Markdown."""
    out = text
    for t in sorted({stem(w.lower()) if w.isalpha() else w for w in terms(query)}, key=len, reverse=True):
        pattern = rf"\b({re.escape(t)}\w*)" if t.isalpha() else rf"(?<![\d.])({re.escape(t)})(?![\d.])"
        out = re.sub(pattern, r"**\1**", out, flags=re.IGNORECASE)
    return re.sub(r"\*{4,}", "**", out)  # never nest the markers


def snippet(text: str, query: str, width: int = 260) -> str:
    """A window of the text around the first matching word, with ellipses."""
    flat = re.sub(r"\s+", " ", text).strip()
    positions = [m.start() for t in terms(query) for m in [re.search(re.escape(stem(t.lower()) if t.isalpha() else t), flat, re.I)] if m]
    start = max(0, min(positions) - 60) if positions else 0
    piece = flat[start:start + width]
    return ("..." if start else "") + piece + ("..." if start + width < len(flat) else "")


def find(query: str, collection: str = None, source_types: list = None, limit: int = 30, newest_first: bool = False) -> list:
    """Documents matching the query, best first. Each result carries its best-matching section's
    heading and a highlighted snippet. Collection/source filters are applied before ranking."""
    units, _ = load_units()
    seen, results = set(), []
    for hit in search(query, collection, k=120):  # many sections, then grouped into documents
        uid = unit_key(hit)
        if uid in seen or (source_types and units[uid]["source_type"] not in source_types):
            continue
        seen.add(uid)
        results.append({**units[uid], "score": hit["score"], "match_heading": hit["heading"],
                        "snippet": highlight(snippet(hit["text"], query), query)})
    if newest_first:
        results.sort(key=lambda r: r["date"], reverse=True)
    return results[:limit]


def stats() -> dict:
    """Counts for the page header."""
    units, grouped = load_units()
    by_type = {}
    for u in units.values():
        by_type[u["source_name"]] = by_type.get(u["source_name"], 0) + 1
    return {"documents": len(units), "sections": sum(len(v) for v in grouped.values()), "by_type": by_type}
