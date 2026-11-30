"""Reading and saving verified summaries. No model, no API library: the public app imports this.

A summary is stored with a hash of the document text it was written from; if the text changes
(a re-ingest) the saved summary is stale and is never shown as current.
"""
import hashlib
import json
import threading

from src import config
from src.find import unit_text

SUMMARIES_PATH = config.ROOT / "data" / "summaries.json"
_lock = threading.Lock()


def text_hash(uid: str) -> str:
    return hashlib.sha1(unit_text(uid).encode()).hexdigest()[:16]


def load_all() -> dict:
    return json.loads(SUMMARIES_PATH.read_text()) if SUMMARIES_PATH.exists() else {}


def get_cached(uid: str):
    """The saved summary if it exists AND the document text is unchanged since it was written."""
    saved = load_all().get(uid)
    return saved if saved and saved.get("text_hash") == text_hash(uid) else None


def save(summary: dict) -> None:
    with _lock:  # several workers may finish at once
        data = load_all()
        data[summary["unit_id"]] = summary
        SUMMARIES_PATH.parent.mkdir(parents=True, exist_ok=True)
        SUMMARIES_PATH.write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True))


def as_response(summary: dict) -> dict:
    """A summary in the shape src.render understands, so it displays like any other answer."""
    ok = summary["status"] == "verified"
    note = ("" if not summary["partial"] else
            f"Summarizes the first {summary['covered_sections']} of {summary['total_sections']} sections of this long document.")
    return {"question": f"Summary: {summary['label']}", "category": summary["mode"], "reason": note or "Summary of the whole document",
            "status": "answered" if ok else "withheld", "message": "" if ok else config.NOT_ADDRESSED,
            "statements": summary["statements"], "passages": summary["passages"], "problems": summary["problems"],
            "warnings": summary["warnings"] + ([note] if note else []), "served_by": {"summary": summary.get("served_by")},
            "generated_at": summary.get("generated_at")}
