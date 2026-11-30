"""The Summary button: a short, cited summary of ONE document (what it says, never what it means).

Same safeguards as every answer: only the document's own text is given to the model, every statement
carries a citation, and the verifier checks numbers, dates and modal words (retry once, then withhold).
Verified summaries are saved in data/summaries.json with a hash of the document text, so:
  * the public app can show them with no API key and no cost per click, and
  * after a re-ingest a summary whose text changed is treated as stale, never shown as current.
Pre-generate:  python -m src.summarize --all        (spends API credit; --dry-run shows the count first)
"""
import argparse
import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from src import config
from src.answer import answer
from src.find import load_units, unit_text
from src.llm import CallError, RefusalError, get_client
from src.verify import verify

SUMMARIES_PATH = config.ROOT / "data" / "summaries.json"
WORD_BUDGET = 3000  # a longer document is summarized from its first sections and labeled partial
MAX_STATEMENTS = 8  # the prompt asks for 3 to 6; more than this triggers one retry
_lock = threading.Lock()


def text_hash(uid: str) -> str:
    return hashlib.sha1(unit_text(uid).encode()).hexdigest()[:16]


def passages_for(uid: str) -> tuple:
    """(passages for the model, covered section count, total sections). Whole document up to the word budget."""
    units, grouped = load_units()
    taken, words = [], 0
    for sec in grouped[uid]:
        n = len(sec["text"].split())
        if taken and words + n > WORD_BUDGET:
            break
        taken.append({**sec, "label": units[uid]["label"] if units[uid]["source_type"] == "ecfr" else sec["label"]})
        words += n
    return taken, len(taken), len(grouped[uid])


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


def summarize(uid: str, *, client=None, use_level2: bool = True) -> dict:
    """Generate (not read from cache) and verify one summary. Returns the summary record; does not save."""
    units, _ = load_units()
    unit = units[uid]
    passages, covered, total = passages_for(uid)
    mode = "summary" if unit["source_type"] == "funding_notice" else "document_summary"  # funding: eligibility/award/deadline fields
    question = f"Summarize this document: {unit['label']}"
    meta, feedback, result, check = {}, None, None, {"passed": False, "problems": ["no statements"], "warnings": []}
    fallback = None  # a verified answer that was merely too long, kept if the retry does not improve on it
    for attempt in (1, 2):
        result = answer(question, mode, passages, client=client, meta=meta, feedback=feedback)
        if result["no_answer"] or not result["statements"]:
            check = {"passed": False, "problems": ["the model returned no cited statements"], "warnings": []}
            break
        check = verify(result, passages, use_level2=use_level2, client=client)
        too_long = mode == "document_summary" and len(result["statements"]) > MAX_STATEMENTS
        if check["passed"] and not too_long:
            break
        if check["passed"]:  # faithful but long: ask once for a shorter one
            fallback = (result, check)
            feedback = [f"the summary has {len(result['statements'])} statements; write at most {MAX_STATEMENTS} short ones "
                        "(3 to 6 is ideal), keeping every number, date and modal word exact"]
        else:
            feedback = check["problems"]
    if fallback and (not check["passed"] or len(result["statements"]) > MAX_STATEMENTS):
        result, check = fallback  # the retry failed verification or was still long: keep the faithful long one
        check = {**check, "warnings": check["warnings"] + [f"Longer than the 3 to 6 statement target ({len(result['statements'])} statements)."]}
    verified = check["passed"]
    cited_ids = {c["section_id"] for st in result["statements"] for c in st["citations"]} if verified else set()
    return {
        "unit_id": uid, "label": unit["label"], "url": unit["url"], "mode": mode, "status": "verified" if verified else "withheld",
        "statements": result["statements"] if verified else [], "problems": check["problems"], "warnings": check["warnings"],
        "passages": [{"id": p["id"], "label": p["label"], "url": p["url"], "heading": p["heading"], "text": p["text"], "score": None}
                     for p in passages if p["id"] in cited_ids],
        "covered_sections": covered, "total_sections": total, "partial": covered < total, "text_hash": text_hash(uid),
        "served_by": meta.get("served_by"), "attempts": attempt,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def get_or_create(uid: str, *, client=None, allow_generate: bool = False):
    """Cached summary if fresh; else generate (only when allow_generate) and save; else None."""
    cached = get_cached(uid)
    if cached or not allow_generate:
        return cached
    summary = summarize(uid, client=client)
    save(summary)
    return summary


def as_response(summary: dict) -> dict:
    """A summary in the shape src.render understands, so it displays like any other answer."""
    ok = summary["status"] == "verified"
    note = ("" if not summary["partial"] else
            f"Summarizes the first {summary['covered_sections']} of {summary['total_sections']} sections of this long document.")
    return {"question": f"Summary: {summary['label']}", "category": summary["mode"], "reason": note or "Summary of the whole document",
            "status": "answered" if ok else "withheld", "message": "" if ok else config.NOT_ADDRESSED,
            "statements": summary["statements"], "passages": summary["passages"], "problems": summary["problems"],
            "warnings": summary["warnings"] + ([note] if note else []), "served_by": {"summary": summary.get("served_by")}}


def main() -> None:
    parser = argparse.ArgumentParser(description="Pre-generate verified summaries for documents")
    parser.add_argument("--all", action="store_true", help="every document not already summarized (fresh)")
    parser.add_argument("--only", nargs="*", help="specific document ids")
    parser.add_argument("--limit", type=int, help="at most this many")
    parser.add_argument("--force", action="store_true", help="redo even if a fresh summary exists")
    parser.add_argument("--dry-run", action="store_true", help="count what would run, spend nothing")
    args = parser.parse_args()
    units, _ = load_units()
    todo = [u for u in (args.only or units) if args.force or not get_cached(u)]
    todo = todo[: args.limit] if args.limit else todo
    print(f"{len(todo)} of {len(units)} documents need a summary (rough cost at about $0.015 each: ${len(todo) * 0.015:.2f})")
    if args.dry_run or not todo:
        return
    client = get_client()

    def one(uid):
        try:
            s = summarize(uid, client=client)
            save(s)
            return uid, s["status"], len(s["statements"])
        except (RefusalError, CallError) as err:
            return uid, f"error: {err}", 0

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(one, todo))
    bad = [r for r in results if r[1] != "verified"]
    print(f"done: {len(results) - len(bad)} verified, {len(bad)} withheld or failed")
    for uid, status, _n in bad:
        print(f"  {uid}: {status}")


if __name__ == "__main__":
    main()
