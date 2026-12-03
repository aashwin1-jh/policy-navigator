"""What changed: compare two dated eCFR versions of one section. Plain code, NO model call.

The eCFR keeps every past version of a section. This fetches the section on two dates, lines the
paragraphs up, and reports which were added, removed or reworded, each with its paragraph designator
and both texts side by side. It reports differences in the text; it does not say what they mean.

    python -m src.compare 435.916 2026-01-01              # that date vs the current text
    python -m src.compare 70.6 2024-01-01 2026-01-01
Fetched versions are saved under the repository's versions/ folder, so a comparison works offline afterwards.
"""
import difflib
import json
import re
import sys

import requests

from src import config
from src.ingest_ecfr import BASE, current_date, parse_part
from src.pinpoint import paragraphs

DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
SECTION_RE = re.compile(r"(?<![\d.])(\d{1,4}\.\d{1,4}[a-z]?)(?![\d.])")
INTENT_RE = re.compile(r"\b(what(?:'s| has| is)? changed|what changed|changes? (?:to|in|between|since)|differences? between|"
                       r"compare|amended since|how (?:did|has) .{0,60} changed?)\b", re.I)


class CompareError(RuntimeError):
    """A version could not be fetched or read."""


def _path(title: int, section: str, on: str):
    return config.VERSIONS_DIR / f"title-{title}" / section / f"{on}.json"


def view_url(title: int, section: str, on: str) -> str:
    return f"https://www.ecfr.gov/on/{on}/title-{title}/section-{section}"


def _body(resp) -> str:
    """The response as text. The eCFR sends XML without naming its encoding, so `requests` would guess Latin-1 and
    turn '§' into 'Â§'. The file is UTF-8, so decode the bytes as UTF-8."""
    raw = getattr(resp, "content", None)
    return raw.decode("utf-8") if isinstance(raw, bytes) else resp.text


def fetch_section(title: int, section: str, on: str, get=None) -> dict:
    """{title, section, date, heading, text} for the section as it read on `on` (YYYY-MM-DD). Cached on disk."""
    path = _path(title, section, on)
    if path.exists():
        return json.loads(path.read_text())
    try:
        resp = (get or requests.get)(f"{BASE}/full/{on}/title-{title}.xml",
                                     params={"part": section.split(".")[0], "section": section}, timeout=60)
    except requests.RequestException as err:
        raise CompareError(f"Could not reach the eCFR ({type(err).__name__}).") from err
    if resp.status_code == 404:
        raise CompareError(f"The eCFR has no text for {title} CFR {section} on {on}. The section may not have existed then, "
                           "or the date is outside what the eCFR keeps.")
    if resp.status_code != 200:
        raise CompareError(f"The eCFR answered with status {resp.status_code} for {title} CFR {section} on {on}.")
    try:
        _, sections = parse_part(_body(resp))
    except Exception as err:
        raise CompareError(f"Could not read the eCFR's answer for {title} CFR {section} on {on}.") from err
    match = next((s for s in sections if s["number"] == section), sections[0] if sections else None)
    if not match or not match["text"].strip():
        raise CompareError(f"No text found for {title} CFR {section} on {on}.")
    rec = {"title": title, "section": section, "date": on, "heading": match["heading"], "text": match["text"]}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rec, ensure_ascii=False, indent=1))
    return rec


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def diff_paragraphs(old_text: str, new_text: str) -> list:
    """[{type: changed|added|removed, where_old, where_new, old, new}] between two versions of a section."""
    old, new = paragraphs(old_text), paragraphs(new_text)
    a, b = [_norm(p) for _, p in old], [_norm(p) for _, p in new]
    changes = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        olds, news = list(range(i1, i2)), list(range(j1, j2))
        while olds and news:  # pair reworded paragraphs in order
            i, j = olds.pop(0), news.pop(0)
            changes.append({"type": "changed", "where_old": old[i][0], "where_new": new[j][0], "old": old[i][1], "new": new[j][1]})
        for i in olds:
            changes.append({"type": "removed", "where_old": old[i][0], "where_new": "", "old": old[i][1], "new": ""})
        for j in news:
            changes.append({"type": "added", "where_old": "", "where_new": new[j][0], "old": "", "new": new[j][1]})
    return changes


def compare(section: str, date_from: str, date_to: str = "current", title: int = None, get=None) -> dict:
    """Compare one section on two dates. `date_to='current'` uses the eCFR's newest date for the title."""
    title = title or config.REPO["ecfr"]["title"]
    if date_to == "current":
        try:
            date_to = current_date(title)
        except Exception as err:
            raise CompareError(f"Could not read the eCFR's current date ({type(err).__name__}).") from err
    if date_from > date_to:
        date_from, date_to = date_to, date_from
    a, b = fetch_section(title, section, date_from, get), fetch_section(title, section, date_to, get)
    changes = diff_paragraphs(a["text"], b["text"])
    return {"title": title, "section": section, "from": date_from, "to": date_to, "heading_from": a["heading"],
            "heading_to": b["heading"], "heading_changed": _norm(a["heading"]) != _norm(b["heading"]),
            "identical": not changes and _norm(a["heading"]) == _norm(b["heading"]), "changes": changes,
            "url_from": view_url(title, section, date_from), "url_to": view_url(title, section, date_to)}


def to_markdown(c: dict) -> str:
    """The comparison as Markdown: both texts quoted, with dates, paragraph designators and links."""
    cite = f"{c['title']} CFR {c['section']}"
    lines = [f"**{cite}: text on {c['from']} compared with {c['to']}**", "",
             f"Sources: [{cite} on {c['from']}]({c['url_from']}) · [{cite} on {c['to']}]({c['url_to']})", ""]
    if c["identical"]:
        return "\n".join(lines + ["The text of this section is the same on both dates."])
    if c["heading_changed"]:
        lines += [f"Heading on {c['from']}: {c['heading_from']}", f"Heading on {c['to']}: {c['heading_to']}", ""]
    words = {"changed": "Reworded", "added": "Added", "removed": "Removed"}
    for n, ch in enumerate(c["changes"], 1):
        where = ch["where_new"] or ch["where_old"]
        lines.append(f"**{n}. {words[ch['type']]}** {cite}{where}")
        if ch["old"]:
            lines += ["", f"> {ch['old']}", ">", f"> *{cite}{ch['where_old']} on {c['from']}*"]
        if ch["new"]:
            lines += ["", f"> {ch['new']}", ">", f"> *{cite}{ch['where_new']} on {c['to']}*"]
        lines.append("")
    lines.append("This lists differences in the text only. It does not say what the changes mean; a qualified person must interpret them.")
    return "\n".join(lines)


def intent(question: str):
    """None, or {'section', 'dates'} when the question asks what changed in a section (decided by code)."""
    if not INTENT_RE.search(question):
        return None
    sec = SECTION_RE.search(DATE_RE.sub(" ", question))
    return {"section": sec.group(1) if sec else "", "dates": DATE_RE.findall(question)[:2]}


HELP = ("To see what changed in a regulation, give the section number and at least one date, for example: "
        "\"What changed in 42 CFR 435.916 since 2026-01-01?\" The comparison is made by code from two dated eCFR "
        "versions. Federal Register and funding notices are single documents and have no versions to compare.")


def saved() -> list:
    """Comparisons that can be rebuilt offline: (title, section, [dates]) for every section with two or more saved versions."""
    out = []
    if config.VERSIONS_DIR.exists():
        for sec_dir in sorted(config.VERSIONS_DIR.glob("title-*/*")):
            dates = sorted(p.stem for p in sec_dir.glob("*.json"))
            if len(dates) >= 2:
                out.append((int(sec_dir.parent.name.split("-")[1]), sec_dir.name, dates))
    return out


def main() -> None:
    args = sys.argv[1:]
    if len(args) < 2:
        sys.exit("usage: python -m src.compare <section> <from YYYY-MM-DD> [to YYYY-MM-DD]")
    try:
        print(to_markdown(compare(args[0], args[1], args[2] if len(args) > 2 else "current")))
    except CompareError as err:
        sys.exit(str(err))


if __name__ == "__main__":
    main()
