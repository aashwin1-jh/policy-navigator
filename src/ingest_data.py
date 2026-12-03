"""Download the public data tables a repository lists under `datasets:` and save them unchanged.

    python -m src.ingest_data --repo hhs_medicaid                      # download by the dataset's identifier
    python -m src.ingest_data --repo hhs_medicaid --from-file my.csv   # use a CSV you downloaded yourself (no network)

Writes <id>.csv (the publisher's file, byte for byte) and <id>.meta.json (where it came from, when, how many rows)
to the repository's datasets folder. Code only: no model call, no API key. Every value stays text, exactly as published.
"""
import argparse
import csv
import io
import json
import os
import time
from datetime import date

import requests

PAUSE = 1.0   # seconds between requests: be polite to the server
TIMEOUT = 120


class DataIngestError(RuntimeError):
    """The dataset could not be fetched, or what was fetched does not match what was expected."""


def parse_csv(text: str) -> tuple:
    """(header, rows) with every cell kept as text."""
    reader = csv.DictReader(io.StringIO(text))
    rows = list(reader)
    return list(reader.fieldnames or []), rows


def required_columns(ds: dict) -> list:
    """Every column the repository file says the tool will read."""
    cols = [ds["state_field"], ds["period_field"], ds["status_field"]]
    cols += [ds[k] for k in ("state_name_field", "final_field") if ds.get(k)]
    for m in ds["measures"]:
        cols += [m["column"], m["column"] + ds["footnote_suffix"]]
    return cols


def check_header(ds: dict, header: list) -> None:
    """Stop with the exact difference if a configured column is missing or renamed."""
    missing = [c for c in required_columns(ds) if c not in header]
    if missing:
        raise DataIngestError(f"{ds['id']}: the file has no column named: " + "; ".join(repr(m) for m in missing)
                              + f"\nThe file's columns are: {header}")


def _get(url: str, **kw):
    resp = requests.get(url, timeout=TIMEOUT, headers={"User-Agent": "policy-navigator (public data demo)"}, **kw)
    resp.raise_for_status()
    time.sleep(PAUSE)
    return resp


def fetch_data_medicaid_gov(ds: dict) -> dict:
    """Adapter for data.medicaid.gov: look the dataset up by identifier, download its current CSV file,
    and ask the datastore how many rows it holds. Returns {'text', 'meta'}."""
    base = ds["api_base"].rstrip("/")
    item_url = f"{base}/metastore/schemas/dataset/items/{ds['identifier']}"
    item = _get(item_url).json()
    if item.get("identifier") != ds["identifier"]:
        raise DataIngestError(f"{ds['id']}: the site returned a different dataset ({item.get('identifier')!r})")
    dist = next((d for d in item.get("distribution", []) if d.get("downloadURL")), None)
    if dist is None:
        raise DataIngestError(f"{ds['id']}: the dataset lists no downloadable file")
    text = _get(dist["downloadURL"]).content.decode("utf-8-sig")
    count_url = f"{base}/datastore/query/{ds['identifier']}/0?limit=1&results=false&count=true"
    reported = _get(count_url).json().get("count")
    columns = {}
    if dist.get("describedBy"):
        try:
            fields = _get(dist["describedBy"]).json()["data"]["fields"]
            columns = {f["name"]: f.get("description", "") for f in fields}
        except (requests.RequestException, KeyError, ValueError):
            columns = {}   # the dictionary is a nice-to-have; the data file is what matters
    return {"text": text, "meta": {
        "source": "downloaded from the publisher", "title_on_site": item.get("title", ""), "modified": item.get("modified", ""),
        "request_urls": [item_url, dist["downloadURL"], count_url], "file_name": dist["downloadURL"].rsplit("/", 1)[-1],
        "rows_reported_by_api": reported, "data_dictionary": dist.get("describedBy", ""), "column_descriptions": columns}}


ADAPTERS = {"data_medicaid_gov": fetch_data_medicaid_gov}


def save(ds: dict, text: str, meta: dict, out_dir, retrieved: str = None) -> dict:
    """Check the header, check the row count, then write the CSV unchanged and its meta file."""
    header, rows = parse_csv(text)
    check_header(ds, header)
    reported = meta.get("rows_reported_by_api")
    print(f"{ds['id']}: {len(rows)} rows in the file; the publisher's API reports {reported if reported is not None else 'n/a (file supplied by hand)'}")
    if reported is not None and int(reported) != len(rows):
        raise DataIngestError(f"{ds['id']}: row count mismatch (file {len(rows)}, API {reported}), so nothing was saved")
    periods = sorted({r[ds["period_field"]] for r in rows if r[ds["period_field"]]})
    full = {"id": ds["id"], "title": ds["title"], "publisher": ds["publisher"], "identifier": ds["identifier"],
            "landing_page": ds["landing_page"], "retrieved": retrieved or date.today().isoformat(), "rows": len(rows),
            "columns": header, "oldest_period": periods[0] if periods else "", "newest_period": periods[-1] if periods else "", **meta}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / f"{ds['id']}.csv").write_text(text, encoding="utf-8", newline="")
    (out_dir / f"{ds['id']}.meta.json").write_text(json.dumps(full, indent=1, ensure_ascii=False))
    return full


def ingest(ds: dict, out_dir, from_file: str = None) -> dict:
    """One dataset: from a file the author supplied, or from the publisher."""
    if from_file:
        with open(from_file, encoding="utf-8-sig", newline="") as fh:
            text = fh.read()
        meta = {"source": "uploaded by the author", "file_name": os.path.basename(from_file), "rows_reported_by_api": None,
                "modified": "", "request_urls": [], "data_dictionary": "", "column_descriptions": {}}
    else:
        if ds["source"] not in ADAPTERS:
            raise DataIngestError(f"{ds['id']}: no adapter for source {ds['source']!r}. Known: {', '.join(ADAPTERS)}")
        got = ADAPTERS[ds["source"]](ds)
        text, meta = got["text"], got["meta"]
    return save(ds, text, meta, out_dir)


def main() -> None:
    parser = argparse.ArgumentParser(description="Download the data tables of one repository")
    parser.add_argument("--repo", help="repository id (a file name in repositories/, without .yaml)")
    parser.add_argument("--dataset", help="only this dataset id")
    parser.add_argument("--from-file", help="use this CSV instead of downloading (needs --dataset if the repository has several)")
    args = parser.parse_args()
    if args.repo:
        os.environ["NAV_REPO"] = args.repo  # must be set before src.config is imported
    from src import config
    todo = [d for d in config.REPO["datasets"] if not args.dataset or d["id"] == args.dataset]
    if not todo:
        raise SystemExit(f"Repository {config.REPO['id']!r} lists no matching dataset.")
    if args.from_file and len(todo) != 1:
        raise SystemExit("--from-file needs exactly one dataset: add --dataset <id>.")
    for ds in todo:
        try:
            meta = ingest(ds, config.DATASETS_DIR, args.from_file)
        except (DataIngestError, requests.RequestException) as err:
            raise SystemExit(f"FAILED: {err}")
        print(f"saved {config.DATASETS_DIR / (ds['id'] + '.csv')}: {meta['rows']} rows, periods {meta['oldest_period']} to "
              f"{meta['newest_period']}, retrieved {meta['retrieved']}, publisher last modified {meta['modified'] or 'not recorded'}")


if __name__ == "__main__":
    main()
