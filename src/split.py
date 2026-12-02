"""B4: split every raw document into labeled sections of about 200-400 words.

Each section carries a label (collection, source type, title, heading, date, URL) so a
citation can point to the exact place. Sentences are never cut in half.
Run: python -m src.split
"""
import json
import random
import re
from collections import Counter

from src import config
from src.textutil import chunk_paragraphs, split_sentences, word_count

LABEL_PREFIX = re.compile(r"^([A-Z][A-Z ,\-/&]{2,60}):\s+(.*)$", re.S)  # "SUMMARY: ..." style


def make_label(sec: dict) -> str:
    """Human-readable source label, used as the citation title."""
    if sec["source_type"] == "ecfr":
        return f"{sec['title']}, {sec['heading']} (eCFR, as of {sec['date']})"
    if sec["source_type"] == "federal_register":
        return f"{sec['title']} - {sec['heading']} (Federal Register, {sec['date']})"
    return f"{sec['title']} - {sec['heading']} (Grants.gov funding notice, {sec['date'] or 'undated'})"


def _section(doc: dict, n: str, heading: str, text: str) -> dict:
    sec = {"id": f"{doc['id']}:{n}", "doc_id": doc["id"], "collection": doc["collection"],
           "source_type": doc["source_type"], "title": doc["title"], "heading": heading,
           "date": doc.get("date", ""), "url": doc["url"], "text": text.strip()}
    sec["label"] = make_label(sec)
    return sec


def _split_long(doc: dict, base: str, heading: str, text: str) -> list:
    """One heading + body -> one or more sections (paragraph groups, sentence-safe)."""
    paras = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    if word_count(text) <= config.MAX_SECTION_WORDS:
        return [_section(doc, base, heading, text)]
    chunks = chunk_paragraphs(paras, config.TARGET_WORDS, config.MAX_SECTION_WORDS)
    return [_section(doc, f"{base}#{i}", f"{heading} (part {i} of {len(chunks)})", c)
            for i, c in enumerate(chunks, 1)]


def is_heading(par: str) -> bool:
    """A short single line without sentence punctuation, e.g. 'Background' or 'III. Legal Authority'."""
    p = par.strip()
    return 0 < len(p.split()) <= 14 and "\n" not in p and not p.endswith((".", ";", ",")) or \
        bool(re.fullmatch(r"(?:[IVX]+|[A-Z])\.\s+.{3,100}", p) and word_count(p) <= 16)


def split_federal_register(doc: dict) -> list:
    """Paragraphs grouped to ~300 words; each section is labeled by its nearest heading."""
    sections, buf, buf_heading, current, n = [], [], "Document start", "Document start", 0

    def flush():
        nonlocal buf, n
        if buf:
            n += 1
            sections.extend(_split_long(doc, str(n), buf_heading, "\n\n".join(buf)))
            buf = []

    for par in (p for p in re.split(r"\n\s*\n", doc["text"]) if p.strip()):
        m = LABEL_PREFIX.match(par)
        if is_heading(par) and not m:
            current = par.strip()
            continue  # headings label the following text; they are not text themselves
        if m:
            current = m.group(1).title()
        if buf and word_count(" ".join(buf)) + word_count(par) > config.TARGET_WORDS:
            flush()
        if not buf:
            buf_heading = current
        buf.append(par)
    flush()
    # fold tiny trailing scraps (< 40 words) into the previous section so no stub is indexed
    merged = []
    for s in sections:
        if merged and word_count(s["text"]) < 40 and merged[-1]["doc_id"] == s["doc_id"]:
            merged[-1]["text"] += "\n\n" + s["text"]
        else:
            merged.append(s)
    return merged


def split_document(doc: dict) -> list:
    """Dispatch by source type."""
    if doc["source_type"] == "ecfr":
        out = []
        for s in doc["sections"]:
            if s["text"].strip():
                out.extend(_split_long(doc, s["number"], s["heading"], s["text"]))
        return out
    if doc["source_type"] == "funding_notice":
        out = []
        for i, s in enumerate(doc["sections"], 1):
            out.extend(_split_long(doc, str(i), s["heading"], s["text"]))
        return out
    return split_federal_register(doc)


def build_index() -> list:
    """Split everything in data/raw/ and write data/index/sections.jsonl."""
    sections = []
    for path in sorted(config.RAW_DIR.rglob("*.json")):
        sections.extend(split_document(json.loads(path.read_text())))
    # "[Reserved]" placeholders and stubs carry no content worth retrieving or citing
    sections = [s for s in sections if word_count(s["text"]) >= 8
                and not re.fullmatch(r"\[?reserved\]?\.?", s["text"].strip(), re.I)]
    config.INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    with config.INDEX_PATH.open("w") as fh:
        for s in sections:
            fh.write(json.dumps(s, ensure_ascii=False) + "\n")
    return sections


MONTH_DATE = re.compile(r"Application due date:\s*([A-Z][a-z]+ \d{1,2}, \d{4})")


def doc_meta_record(doc: dict) -> dict:
    """What the status label needs about one raw document (type, dates). Kept beside the index, not in it,
    so adding it never changes the frozen sections file."""
    rec = {"source_type": doc["source_type"], "date": doc.get("date", "")}
    if doc["source_type"] == "ecfr":
        rec["as_of"] = doc.get("as_of") or doc.get("date", "")
    elif doc["source_type"] == "federal_register":
        for key in ("doc_type", "action", "effective_on", "comments_close_on", "agency"):
            rec[key] = doc.get(key) or ""
    else:
        due = doc.get("due_date") or ""
        if not due:  # older snapshots: read it from the notice's own "Key dates" text
            for s in doc.get("sections", []):
                m = MONTH_DATE.search(s.get("text", ""))
                if m:
                    from datetime import datetime
                    due = datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat()
                    break
        rec.update(due_date=due, opp_status=doc.get("opp_status") or "", agency=doc.get("agency") or "")
    return rec


def build_meta() -> dict:
    """Write doc_meta.json next to the index: {document id: type and dates}."""
    meta = {}
    for path in sorted(config.RAW_DIR.rglob("*.json")):
        doc = json.loads(path.read_text())
        if isinstance(doc, dict) and "source_type" in doc:
            meta[doc["id"]] = doc_meta_record(doc)
    out = config.INDEX_PATH.parent / "doc_meta.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(meta, indent=1, ensure_ascii=False, sort_keys=True))
    return meta


def main() -> None:
    import sys
    if "--meta-only" in sys.argv:  # status metadata only: leaves sections.jsonl untouched
        print(f"wrote status metadata for {len(build_meta())} documents (index not rebuilt)")
        return
    sections = build_index()
    build_meta()
    docs = {(s["source_type"], s["doc_id"]) for s in sections}
    print("documents per source:", dict(Counter(t for t, _ in docs)),
          "(eCFR counts parts as documents; compare with what you meant to ingest)")
    print("sections per collection:", dict(Counter(s["collection"] for s in sections)))
    print("by source:", dict(Counter(s["source_type"] for s in sections)))
    words = sorted(word_count(s["text"]) for s in sections)
    print(f"words per section: min {words[0]}, median {words[len(words)//2]}, max {words[-1]}")
    random.seed(1)
    for s in random.sample(sections, 3):
        print(f"\n[{s['id']}] {s['label']}\n{s['text'][:240]}...")


if __name__ == "__main__":
    main()
