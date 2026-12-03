"""Read saved public data tables and report cells from them. Code only: no model, no API library.

The tool reports what the file shows. It never says why a number changed, what will happen next, or what
anyone should do. Every value is the cell exactly as published; a blank or non-numeric cell stays what it is
and is never turned into zero or estimated.
"""
import csv
import json
import re

from src import config, status

NUMBER = re.compile(r"-?\d+(\.\d+)?")
FIXED_NOTE = ("These are counts reported by states to CMS. This tool shows what was reported. "
              "It does not say why a number changed, and it does not connect any change to a rule.")
BESIDE_NOTE = "Shown side by side at your request. The tool does not say whether one affected the other."
CAUSAL_REFUSAL = ("I can show what states reported, but I can't say why a number changed, what will happen next, or what it "
                  "means for a decision. Here is the data and, if you choose one, the rule text. A qualified person must interpret them.")
CALCULATED = "calculated by this tool from the two reported values"
REPORTS = {"latest": "the updated report where one exists, otherwise the preliminary report",
           "preliminary": "preliminary reports only", "updated": "updated reports only", "both": "preliminary and updated reports"}
CAUSAL_WORDS = re.compile(r"\b(why|cause[sd]?|causing|because|due to|result of|impact of|effect of|affect(ed|s)?|will|forecast\w*|"
                          r"predict\w*|projection|should|problem|good|bad|worr\w+|mean for|means for)\b", re.I)
_cache = {}


class DataError(ValueError):
    """A request the data cannot answer (unknown dataset, measure, state or period)."""


# ---- loading -------------------------------------------------------------------------------------------
def datasets() -> list:
    """The active repository's dataset definitions (empty for a repository without data)."""
    return config.REPO.get("datasets", [])


def spec(dataset_id: str) -> dict:
    for ds in datasets():
        if ds["id"] == dataset_id:
            return ds
    raise DataError(f"No dataset named {dataset_id!r} in this repository.")


def paths(dataset_id: str) -> tuple:
    return config.DATASETS_DIR / f"{dataset_id}.csv", config.DATASETS_DIR / f"{dataset_id}.meta.json"


def available(dataset_id: str) -> bool:
    return all(p.exists() for p in paths(dataset_id))


def load(dataset_id: str) -> tuple:
    """(rows, meta): every row of the saved file with every cell as text, and the file's provenance."""
    csv_path, meta_path = paths(dataset_id)
    if not csv_path.exists() or not meta_path.exists():
        raise DataError(f"The data file for {dataset_id!r} has not been downloaded. Run: python -m src.ingest_data")
    key = (str(csv_path), csv_path.stat().st_mtime)
    if _cache.get("key") != key:
        with open(csv_path, encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))
        _cache.update(key=key, rows=rows, meta=json.loads(meta_path.read_text()))
    return _cache["rows"], _cache["meta"]


def measures(dataset_id: str) -> dict:
    return {m["key"]: m for m in spec(dataset_id)["measures"]}


def states(dataset_id: str) -> dict:
    """{abbreviation: name} for every state in the file."""
    ds = spec(dataset_id)
    rows, _ = load(dataset_id)
    name = ds.get("state_name_field")
    return dict(sorted({r[ds["state_field"]]: (r[name] if name else r[ds["state_field"]]) for r in rows}.items()))


def periods(dataset_id: str) -> list:
    ds = spec(dataset_id)
    rows, _ = load(dataset_id)
    return sorted({r[ds["period_field"]] for r in rows if r[ds["period_field"]]})


def period_label(period: str) -> str:
    """'202608' -> '2026-08' (left alone if it is not six digits)."""
    return f"{period[:4]}-{period[4:]}" if re.fullmatch(r"\d{6}", period or "") else period


# ---- one cell --------------------------------------------------------------------------------------------
def parse_value(text: str):
    """(number or None, note). A number only when the cell is a clean number; otherwise None and what the cell held."""
    cell = (text or "").strip()
    if cell == "":
        return None, "the cell is blank in the published file (not reported)"
    if NUMBER.fullmatch(cell):
        return (float(cell) if "." in cell else int(cell)), ""
    return None, f"the cell contains {cell!r}, shown as published (not a number)"


def row_status(ds: dict, row: dict) -> str:
    """'preliminary', 'updated' or 'status not recorded': read from the file's own flag, never guessed."""
    return ds.get("status_values", {}).get((row.get(ds["status_field"]) or "").strip(), "status not recorded")


def _view(ds: dict, measure: dict, row: dict, state_names: dict) -> dict:
    text = row[measure["column"]]
    value, note = parse_value(text)
    st = row[ds["state_field"]]
    return {"state": st, "state_name": state_names.get(st, st), "period": row[ds["period_field"]], "value": value, "value_text": text,
            "status": row_status(ds, row), "final_report": (row.get(ds.get("final_field", ""), "") or "").strip(),
            "footnotes": (row.get(measure["column"] + ds["footnote_suffix"]) or "").strip(), "note": note,
            "measure": measure["key"], "measure_label": measure["label"]}


# ---- the query -------------------------------------------------------------------------------------------
def query(dataset_id: str, measure_key: str, states_wanted: list, period_from: str, period_to: str, report: str = "latest") -> dict:
    """Rows for one measure, some states and a month range, each cell exactly as published, plus the citation.

    report: 'latest' (the updated row for a month where the file has one, otherwise the preliminary row),
            'preliminary', 'updated' or 'both'."""
    ds = spec(dataset_id)
    known = measures(dataset_id)
    if measure_key not in known:
        raise DataError(f"Measure {measure_key!r} is not one this tool shows. Allowed: {', '.join(known)}")
    if report not in REPORTS:
        raise DataError(f"report must be one of: {', '.join(REPORTS)}")
    names = states(dataset_id)
    bad = [s for s in states_wanted if s not in names]
    if bad or not states_wanted:
        raise DataError(f"Unknown state(s): {', '.join(bad) or 'none given'}. Use the abbreviations in the file.")
    if period_from > period_to:
        raise DataError("The first month is after the last month.")
    rows, meta = load(dataset_id)
    measure = known[measure_key]
    picked = [_view(ds, measure, r, names) for r in rows
              if r[ds["state_field"]] in states_wanted and period_from <= r[ds["period_field"]] <= period_to]
    if report in ("preliminary", "updated"):
        picked = [p for p in picked if p["status"] == report]
    elif report == "latest":
        best = {}
        for p in picked:   # an updated row replaces the preliminary row for the same state and month
            key = (p["state"], p["period"])
            if key not in best or (p["status"] == "updated" and best[key]["status"] != "updated"):
                best[key] = p
        picked = list(best.values())
    order = {s: i for i, s in enumerate(states_wanted)}
    picked.sort(key=lambda p: (order[p["state"]], p["period"], p["status"]))
    notes = [f"{p['state_name']}, {period_label(p['period'])} ({p['status']}): {p['note']}" for p in picked if p["note"]]
    filt = (f"{ds['title']}; measure: {measure['label']} (column \"{measure['column']}\"); states: {', '.join(states_wanted)}; "
            f"months {period_label(period_from)} to {period_label(period_to)}; {REPORTS[report]}")
    return {"rows": picked, "notes": notes, "measure": measure, "report": report,
            "citation": {"title": ds["title"], "publisher": ds["publisher"], "landing_page": ds["landing_page"], "filter": filt,
                         "retrieved": meta.get("retrieved", ""), "modified": (meta.get("modified") or "")[:10],
                         "file_name": meta.get("file_name", "")}}


def change(row_a: dict, row_b: dict):
    """The difference and percent change from row_a to row_b, or None if either value is missing.
    The result is this tool's arithmetic, not a published figure, and is labelled that way."""
    a, b = row_a["value"], row_b["value"]
    if a is None or b is None:
        return None
    diff = b - a
    return {"from": row_a, "to": row_b, "difference": diff, "percent": None if a == 0 else round(diff / a * 100, 1), "label": CALCULATED}


# ---- statements (fixed templates; no model) ------------------------------------------------------------------
def cite(citation: dict) -> str:
    return (f"Source: {citation['title']}, {citation['publisher']}. Filter: {citation['filter']}. "
            f"Retrieved {citation['retrieved'] or 'date not recorded'}. {citation['landing_page']}")


def shown(row: dict) -> str:
    """The value as the page prints it: the published cell, with thousands separators only when it is a whole number."""
    if isinstance(row["value"], int):
        return f"{row['value']:,}"
    return row["value_text"] if row["value_text"].strip() else "no value (blank in the published file)"


def status_text(row: dict) -> str:
    return status.data_row_label(row)


def statement(row: dict) -> str:
    text = f"{row['state_name']} reported {shown(row)} for {row['measure_label']} in {period_label(row['period'])} ({status_text(row)})."
    if row["footnotes"]:
        text += f" Publisher's footnote: {row['footnotes']}."
    return text


def change_statement(ch: dict) -> str:
    a, b = ch["from"], ch["to"]
    pct = "" if ch["percent"] is None else f", {ch['percent']:+.1f}%"
    return (f"{a['state_name']}, {a['measure_label']}: {shown(a)} in {period_label(a['period'])} ({status_text(a)}) and {shown(b)} in "
            f"{period_label(b['period'])} ({status_text(b)}). Difference: {ch['difference']:+,}{pct} ({ch['label']}; not a published figure).")


def statements(result: dict, limit: int = 12) -> list:
    """One cited statement per state for its newest month in the range, then one first-to-last comparison per state."""
    out, cit = [], cite(result["citation"])
    by_state = {}
    for r in result["rows"]:
        by_state.setdefault(r["state"], []).append(r)
    for rows in by_state.values():
        out.append({"text": statement(rows[-1]), "citation": cit, "kind": "reported"})
    for rows in by_state.values():
        ch = change(rows[0], rows[-1]) if len(rows) > 1 and rows[0]["period"] != rows[-1]["period"] else None
        if ch:
            out.append({"text": change_statement(ch), "citation": cit, "kind": "calculated"})
    return out[:limit]


# ---- the "Ask about this data" box: answered by code, never by a model ---------------------------------------
def ask(text: str, dataset_id: str) -> dict:
    """{'kind': 'refused' | 'lookup' | 'unknown', 'message'}. Causal, predictive and advice questions get the fixed refusal."""
    q = (text or "").strip()
    if not q:
        return {"kind": "unknown", "message": ""}
    if CAUSAL_WORDS.search(q):
        return {"kind": "refused", "message": CAUSAL_REFUSAL}
    names = states(dataset_id)
    low = q.lower()
    found_states = [ab for ab, name in names.items() if name.lower() in low or re.search(rf"\b{ab}\b", q)]
    found_measures = [m["label"] for m in spec(dataset_id)["measures"] if any(w in low for w in m["label"].lower().split() if len(w) > 3)]
    if found_states or found_measures or re.search(r"\b(20\d\d|enroll\w*|month|how many|number)\b", low):
        hint = []
        if found_states:
            hint.append("states: " + ", ".join(found_states))
        if found_measures:
            hint.append("measure: " + found_measures[0])
        return {"kind": "lookup", "message": "The controls above answer this: choose the measure, the states and the months"
                + (f" ({'; '.join(hint)})" if hint else "") + ". The table and statements then show the reported values."}
    return {"kind": "unknown", "message": "This box only points to the controls above or declines. Choose a measure, states and months "
            "to see what was reported; for questions about the rules, use Find."}
