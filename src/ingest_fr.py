"""B1: fetch recent Federal Register documents (public API, no key) and cache them.

Endpoint: GET https://www.federalregister.gov/api/v1/documents.json
  conditions[agencies][]=<slug>  order=newest  per_page  fields[]=...
Full text: each document's `raw_text_url` (plain text).
Run: python -m src.ingest_fr --limit 50
"""
import argparse
import json
import re
import sys
import time

import requests
from bs4 import BeautifulSoup

from src import config

API = "https://www.federalregister.gov/api/v1/documents.json"
FIELDS = ["title", "publication_date", "document_number", "html_url", "type", "raw_text_url", "abstract",
          "action", "dates", "effective_on", "comments_close_on", "cfr_references"]  # the last five feed the status label
# The guide names the "public-health-service" agency, but its newest documents date from 2022:
# HHS now publishes under its sub-agencies. The default therefore uses three current Public
# Health Service agencies (CDC, HRSA, SAMHSA). Pass --agencies public-health-service to use it.
# The agencies, document types and start date now come from the active repository file.
_FR = config.REPO["federal_register"]
DEFAULT_AGENCIES = list(_FR["agencies"])
DEFAULT_TYPES = list(_FR.get("types") or [])      # e.g. RULE, PRORULE, NOTICE; empty = all
DEFAULT_SINCE = str(_FR.get("since") or "")       # YYYY-MM-DD or ""
DEFAULT_LIMIT = int(_FR.get("limit") or 50)
OUT_DIR = config.RAW_DIR / "fr"


def list_documents(agency: str, count: int, types: list = None, since: str = "") -> list:
    """Newest `count` documents of one agency (metadata only), optionally limited by type and date."""
    params = {"conditions[agencies][]": agency, "order": "newest", "per_page": min(count, 100),
              "fields[]": FIELDS}
    if types:
        params["conditions[type][]"] = types
    if since:
        params["conditions[publication_date][gte]"] = since
    resp = requests.get(API, params=params, timeout=30)
    resp.raise_for_status()
    return resp.json().get("results", [])[:count]


def clean_fr_text(raw: str) -> str:
    """The Federal Register's text rendering is <pre>-wrapped HTML with hard-wrapped lines.
    Return plain paragraphs (blank-line separated, lines joined), without markers or email junk."""
    if "<pre" in raw or "<html" in raw:
        soup = BeautifulSoup(raw, "html.parser")
        for a in soup.find_all("a", href=re.compile(r"email-protection")):  # Cloudflare obfuscation
            a.replace_with("[email address omitted]")
        text = (soup.find("pre") or soup).get_text()
    else:
        text = raw
    text = re.sub(r"\[\[Page [^\]]*\]\]", "", text)
    text = re.sub(r"^\s*\[(?:FR Doc No|Federal Register Volume|Pages?)[^\]]*\]\s*$", "", text, flags=re.M)
    text = re.sub(r"^\s*\[(?:Rules and Regulations|Notices|Proposed Rules|Presidential Documents)\]\s*$", "", text, flags=re.M)
    text = re.sub(r"^\s*[-=]{10,}\s*$", "", text, flags=re.M)  # separator rules
    text = re.sub(r"^\s*From the Federal Register Online.*$", "", text, flags=re.M)
    paragraphs = [" ".join(ln.strip() for ln in block.splitlines() if ln.strip())
                  for block in re.split(r"\n\s*\n", text)]
    return "\n\n".join(re.sub(r"\s+", " ", p) for p in paragraphs if p.strip())


def fetch(limit: int, agencies: list, types: list = None, since: str = "") -> dict:
    """Cache up to `limit` documents (split evenly across agencies) and VERIFY the result.

    One failed document no longer stops the run; every failure is collected. At the end the
    per-agency counts are printed and a SystemExit with a non-zero status is raised if anything
    failed, so a partial download can never look like a complete one.
    """
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    per_agency = max(1, limit // len(agencies))
    counts = {a: {"wanted": 0, "ok": 0} for a in agencies}
    failures = []
    for agency in agencies:
        metas = list_documents(agency, per_agency, types, since) if (types or since) else list_documents(agency, per_agency)
        counts[agency]["wanted"] = len(metas)
        if not metas:
            failures.append(f"{agency}: the Federal Register returned no documents. Check the agency name against "
                            "https://www.federalregister.gov/api/v1/agencies and the types/since filters in the repository file.")
        for meta in metas:
            number, path = meta["document_number"], OUT_DIR / f"{meta['document_number']}.json"
            if path.exists():
                counts[agency]["ok"] += 1
                print(f"already cached: {number}")
                continue
            try:
                resp = requests.get(meta["raw_text_url"], timeout=30)
                resp.raise_for_status()
            except requests.RequestException as err:
                failures.append(f"{number} ({agency}): {err}")
                print(f"FAILED: {number}: {err}")
                continue
            doc = {"id": f"fr-{number}", "collection": "policy", "source_type": "federal_register",
                   "title": meta["title"], "date": meta["publication_date"], "url": meta["html_url"],
                   "document_number": number, "doc_type": meta["type"], "agency": agency,
                   "abstract": meta.get("abstract"), "action": meta.get("action"), "dates": meta.get("dates"),
                   "effective_on": meta.get("effective_on"), "comments_close_on": meta.get("comments_close_on"),
                   "cfr_references": meta.get("cfr_references"), "text": clean_fr_text(resp.text)}
            path.write_text(json.dumps(doc, ensure_ascii=False, indent=2))
            counts[agency]["ok"] += 1
            print(f"saved: {number}  {meta['publication_date']}  {meta['title'][:70]}")
            time.sleep(1)  # be polite to the server
    total_ok = sum(c["ok"] for c in counts.values())
    print("\nper agency (have / wanted):")
    for agency, c in counts.items():
        print(f"  {agency}: {c['ok']} / {c['wanted']}")
    print(f"done: {total_ok} documents in {OUT_DIR}")
    if failures:
        raise SystemExit(f"\n{len(failures)} document(s) failed, so the cache is INCOMPLETE:\n  " + "\n  ".join(failures)
                         + "\nRe-run the same command: documents already saved are skipped.")
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch Federal Register documents into data/raw/fr/")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="total documents")
    parser.add_argument("--types", nargs="*", default=DEFAULT_TYPES, help="RULE PRORULE NOTICE PRESDOCU (default: the repository file)")
    parser.add_argument("--since", default=DEFAULT_SINCE, help="only documents published on or after YYYY-MM-DD")
    parser.add_argument("--agencies", nargs="+", default=DEFAULT_AGENCIES, help="agency slugs")
    parser.add_argument("--refresh", action="store_true", help="re-download: clears the cached Federal Register files first")
    args = parser.parse_args()
    if args.refresh and OUT_DIR.exists():
        for old in OUT_DIR.glob("*.json"):
            old.unlink()
    try:
        fetch(args.limit, args.agencies, args.types, args.since)
    except requests.RequestException as err:
        sys.exit(f"Could not reach the Federal Register API: {err}\n"
                 "Download documents by hand into data/raw/fr/ (same JSON shape) and say so in the README.")


if __name__ == "__main__":
    main()
