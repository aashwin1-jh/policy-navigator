"""B3: funding notices. Two public sources, both converted to labeled sections.

1. Grants.gov API (no key): HHS opportunities with their structured synopsis (eligibility, award
   amounts, dates, description).   python -m src.ingest_funding --grants-gov 20
2. PDFs you download by hand into data/raw/funding/ (as in the build guide), converted with
   pypdf with page numbers kept.   python -m src.ingest_funding --pdfs
   Optional data/raw/funding/sources.csv with columns: file, title, url.
Scanned (image-only) PDFs give no text: files under 500 characters are flagged.
"""
import argparse
import csv
import json
import re
import sys
import time
from datetime import datetime

import requests
from pypdf import PdfReader

from src import config
from src.textutil import html_to_text

SEARCH = "https://api.grants.gov/v1/api/search2"
FETCH = "https://api.grants.gov/v1/api/fetchOpportunity"
DETAIL_URL = "https://www.grants.gov/search-results-detail/{}"
_GR = config.REPO.get("grants") or {}                       # agency, keywords and statuses come from the repository file
KEYWORDS = list(_GR.get("keywords") or [])
AGENCY_PREFIX = str(_GR.get("agency_prefix") or "HHS")
STATUSES = "|".join(_GR.get("statuses") or ["posted"])   # Grants.gov takes posted|forecasted|closed|archived
OUT_DIR = config.RAW_DIR / "funding"
MIN_CHARS = 500


HIT_STATUS = {}  # opportunity id -> posted / forecasted / closed, as Grants.gov listed it in the search


def find_hhs_ids(limit: int) -> list:
    """Ids of the repository agency's opportunities (HHS by default), found by its keywords."""
    ids = []
    for kw in KEYWORDS:
        resp = requests.post(SEARCH, json={"rows": 25, "keyword": kw, "oppStatuses": STATUSES}, timeout=30)
        resp.raise_for_status()
        for hit in resp.json()["data"]["oppHits"]:
            if str(hit.get("agencyCode", "")).startswith(AGENCY_PREFIX) and hit["id"] not in ids:
                ids.append(hit["id"])
                HIT_STATUS[str(hit["id"])] = str(hit.get("oppStatus", "")).lower()
        if len(ids) >= limit:
            break
        time.sleep(1)
    return ids[:limit]


def _parse_date(date_str: str):
    """'Jan 13, 2022 12:00:00 AM EST' -> a date (None if missing or unreadable)."""
    try:
        return datetime.strptime(" ".join((date_str or "").split()[:3]), "%b %d, %Y").date()
    except ValueError:
        return None


def _iso(date_str: str) -> str:
    d = _parse_date(date_str)
    return d.isoformat() if d else ""


def _long_date(date_str: str, missing: str = "not listed") -> str:
    """'Feb 11, 2027 12:00:00 AM EST' -> 'February 11, 2027' (the time is dropped: the synopsis
    stores midnight placeholders, not a real deadline hour)."""
    d = _parse_date(date_str)
    return f"{d.strftime('%B')} {d.day}, {d.year}" if d else missing


def _money(formatted: str) -> str:
    """'5,000,000' -> '$5,000,000'; anything else (e.g. 'none') passes through; empty -> 'not listed'."""
    s = (formatted or "").strip()
    return f"${s}" if re.fullmatch(r"[\d,]+", s) else (s or "not listed")


def build_notice(detail: dict, opp_status: str = "") -> dict:
    """Grants.gov opportunity detail -> a raw funding document with labeled sections."""
    syn = detail["synopsis"]
    lst = lambda key: "; ".join(x["description"] for x in syn.get(key) or []) or "not listed"  # noqa: E731
    due = _long_date(syn.get("responseDate", ""), "not listed in this synopsis")
    sections = [
        {"heading": "Overview", "text": "\n".join([
            f"Opportunity number: {detail['opportunityNumber']}", f"Agency: {syn.get('agencyName', '')}",
            f"Funding instrument: {lst('fundingInstruments')}", f"Category: {lst('fundingActivityCategories')}",
            "", html_to_text(syn.get("synopsisDesc", ""))]).strip()},
        {"heading": "Eligibility", "text": "\n".join([
            html_to_text(syn.get("applicantEligibilityDesc", "")), f"Eligible applicant types: {lst('applicantTypes')}"]).strip()},
        {"heading": "Award information", "text": "\n".join([
            f"Estimated total program funding: {_money(syn.get('estimatedFundingFormatted'))}",
            f"Award ceiling: {_money(syn.get('awardCeilingFormatted'))}",
            f"Award floor: {_money(syn.get('awardFloorFormatted'))}",
            f"Expected number of awards: {syn.get('numberOfAwards') or 'not listed'}",
            f"Cost sharing or matching required: {syn.get('costSharing') or 'not listed'}"])},
        {"heading": "Key dates", "text": "\n".join([
            f"Posted date: {_long_date(syn.get('postingDate', ''))}", f"Application due date: {due}",
            f"Archive date: {_long_date(syn.get('archiveDate', ''))}"])},
    ]
    return {"id": f"gg-{detail['id']}", "collection": "funding", "source_type": "funding_notice",
            "title": detail["opportunityTitle"], "date": _iso(syn.get("postingDate", "")),
            "url": DETAIL_URL.format(detail["id"]), "opportunity_number": detail["opportunityNumber"],
            "agency": syn.get("agencyName", ""), "opp_status": opp_status, "due_date": _iso(syn.get("responseDate", "")),
            "sections": [s for s in sections if s["text"].strip()]}


def fetch_grants_gov(limit: int) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for opp_id in find_hhs_ids(limit):
        path = OUT_DIR / f"gg-{opp_id}.json"
        if path.exists():
            print(f"already cached: gg-{opp_id}")
            continue
        resp = requests.post(FETCH, json={"opportunityId": int(opp_id)}, timeout=30)
        resp.raise_for_status()
        notice = build_notice(resp.json()["data"], HIT_STATUS.get(str(opp_id), ""))
        path.write_text(json.dumps(notice, ensure_ascii=False, indent=2))
        print(f"saved: {notice['id']}  {notice['title'][:70]}")
        time.sleep(1)


def convert_pdfs() -> None:
    """Every PDF in data/raw/funding/ -> JSON with page numbers; flag likely scans."""
    sources = {}
    csv_path = OUT_DIR / "sources.csv"
    if csv_path.exists():
        with csv_path.open(newline="", encoding="utf-8-sig") as fh:
            sources = {row["file"]: row for row in csv.DictReader(fh)}
    for pdf in sorted(OUT_DIR.glob("*.pdf")):
        pages = [(i, (p.extract_text() or "").strip()) for i, p in enumerate(PdfReader(str(pdf)).pages, start=1)]
        total = sum(len(t) for _, t in pages)
        meta = sources.get(pdf.name, {})
        first_line = next((ln.strip() for _, t in pages for ln in t.splitlines() if ln.strip()), pdf.stem)
        doc = {"id": f"pdf-{pdf.stem}", "collection": "funding", "source_type": "funding_notice",
               "title": meta.get("title") or first_line[:120], "date": "", "url": meta.get("url", ""),
               "source_file": pdf.name, "sections": [{"heading": f"Page {n}", "text": t} for n, t in pages if t]}
        (OUT_DIR / f"{pdf.stem}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2))
        flag = "  <-- FEWER THAN 500 CHARACTERS: probably scanned; replace with a text-based notice" if total < MIN_CHARS else ""
        print(f"{pdf.name}: {total} characters, {len(pages)} pages{flag}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest funding notices into data/raw/funding/")
    parser.add_argument("--grants-gov", type=int, metavar="N", help="fetch N HHS opportunities from Grants.gov")
    parser.add_argument("--pdfs", action="store_true", help="convert PDFs in data/raw/funding/")
    parser.add_argument("--refresh", action="store_true", help="re-download: clears cached Grants.gov files (gg-*.json) first")
    args = parser.parse_args()
    if not (args.grants_gov or args.pdfs):
        parser.error("choose --grants-gov N and/or --pdfs")
    if args.refresh and args.grants_gov and OUT_DIR.exists():
        for old in OUT_DIR.glob("gg-*.json"):
            old.unlink()
    try:
        if args.grants_gov:
            fetch_grants_gov(args.grants_gov)
        if args.pdfs:
            convert_pdfs()
    except requests.RequestException as err:
        sys.exit(f"Could not reach Grants.gov: {err}\nDownload notices by hand into data/raw/funding/ and use --pdfs.")


if __name__ == "__main__":
    main()
