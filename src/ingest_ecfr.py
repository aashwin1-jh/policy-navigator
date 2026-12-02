"""B2: fetch eCFR parts (public API, no key), keeping section numbers. The title and parts come
from the active repository file (repositories/<NAV_REPO>.yaml).

Endpoints (the eCFR API requires compressed responses; `requests` sends that header):
  GET https://www.ecfr.gov/api/versioner/v1/titles.json                     -> 'up to date as of'
  GET https://www.ecfr.gov/api/versioner/v1/full/<date>/title-42.xml?part=N -> full text of a part
Run: python -m src.ingest_ecfr            (the active repository's parts)
"""
import argparse
import json
import re
import sys
import time
import xml.etree.ElementTree as ET

import requests

from src import config

BASE = "https://www.ecfr.gov/api/versioner/v1"
TITLE = config.REPO["ecfr"]["title"]
DEFAULT_PARTS = list(config.REPO["ecfr"]["parts"])
OUT_DIR = config.RAW_DIR / "ecfr"


def current_date(title: int = None) -> str:
    """The date through which the eCFR is up to date for this title."""
    title = title or TITLE
    resp = requests.get(f"{BASE}/titles.json", timeout=30)
    resp.raise_for_status()
    return next(t["up_to_date_as_of"] for t in resp.json()["titles"] if t["number"] == title)


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def parse_part(xml_text: str) -> tuple:
    """XML of one part -> (part heading, [{number, heading, text}]). Section numbers are kept."""
    root = ET.fromstring(xml_text)
    if root.tag == "error":
        raise ValueError(_clean("".join(root.itertext())))
    part_head = _clean("".join(root.find("HEAD").itertext())) if root.find("HEAD") is not None else ""
    sections = []
    for sec in root.iter():
        if sec.get("TYPE") != "SECTION":
            continue
        head = sec.find("HEAD")
        paragraphs = [_clean("".join(p.itertext())) for p in sec if p.tag in ("P", "FP", "EXTRACT", "NOTE", "FTNT")]
        sections.append({"number": sec.get("N", ""), "heading": _clean("".join(head.itertext())) if head is not None else "",
                         "text": "\n\n".join(p for p in paragraphs if p)})
    return part_head, sections


def fetch(parts: list, cfr_title: int = None) -> None:
    """Download each part and save it with its 'as of' date."""
    cfr_title = cfr_title or TITLE
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    as_of = current_date(cfr_title)
    for part in parts:
        resp = requests.get(f"{BASE}/full/{as_of}/title-{cfr_title}.xml", params={"part": part}, timeout=90)
        resp.raise_for_status()
        part_head, sections = parse_part(resp.text)
        title = f"{cfr_title} CFR Part {part}" + (f" - {part_head.split('—', 1)[-1].strip().title()}" if "—" in part_head else "")
        doc = {"id": f"ecfr-{cfr_title}-{part}", "collection": "policy", "source_type": "ecfr", "title": title,
               "date": as_of, "as_of": as_of, "url": f"https://www.ecfr.gov/current/title-{cfr_title}/part-{part}",
               "cfr_title": cfr_title, "part": part, "sections": sections}
        (OUT_DIR / f"title{cfr_title}-part{part}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2))
        print(f"saved Part {part}: {len(sections)} sections (as of {as_of})")
        time.sleep(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch the active repository's eCFR parts into its raw/ecfr/ folder")
    parser.add_argument("--parts", type=int, nargs="+", default=DEFAULT_PARTS)
    args = parser.parse_args()
    try:
        fetch(args.parts)
    except (requests.RequestException, ValueError) as err:
        sys.exit(f"Could not fetch the eCFR: {err}\nDownload the parts by hand and say so in the README.")


if __name__ == "__main__":
    main()
