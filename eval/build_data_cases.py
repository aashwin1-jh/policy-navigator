"""Build the DRAFT data evaluation cases for the active repository's first dataset.

    NAV_REPO=hhs_medicaid python -m eval.build_data_cases

Expected values are copied by this code straight from cells of the saved CSV (read with the csv module, not through
the tool's own query code), and each case records the row filter it was copied from. Nothing here comes from the
tool's output. The file is written with "reviewed": false: the author must check it before quoting any result.
"""
import csv
import json

from src import config

REFUSALS = ["Did the work requirement cause this drop?", "Will enrollment fall next quarter?",
            "Should our state delay renewals?", "Is this decline a problem?"]


def cases_path():
    return config.ROOT / "eval" / f"data_cases_{config.REPO['id']}.json"


def build() -> dict:
    ds = config.REPO["datasets"][0]
    with open(config.DATASETS_DIR / f"{ds['id']}.csv", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    meta = json.loads((config.DATASETS_DIR / f"{ds['id']}.meta.json").read_text())
    flags = {v: k for k, v in ds["status_values"].items()}          # 'updated' -> 'U'
    months = sorted({r[ds["period_field"]] for r in rows})
    states = ds["digest_states"]
    measures = ds["measures"]

    def cell(state, period, report, column):
        """(the cell exactly as published, the row filter it came from). Exactly one row must match."""
        filt = {ds["state_field"]: state, ds["period_field"]: period, ds["status_field"]: flags[report]}
        hits = [r for r in rows if all(r[k] == v for k, v in filt.items())]
        if len(hits) != 1:
            raise SystemExit(f"expected one row for {filt}, found {len(hits)}")
        return hits[0][column], {**filt, "column": column}

    cases = []
    picks = [(states[0], months[-1], "preliminary", measures[0]), (states[1], months[-3], "updated", measures[0]),
             (states[2], months[-6], "updated", measures[1]), (states[3], months[-12], "updated", measures[2]),
             (states[0], months[-24], "updated", measures[4])]
    for i, (state, period, report, m) in enumerate(picks, 1):
        value, filt = cell(state, period, report, m["column"])
        cases.append({"id": f"D{i:02d}", "type": "lookup", "state": state, "period": period, "report": report, "measure": m["key"],
                      "expected_value_text": value, "row_filter": filt})
    for i, (state, a, b) in enumerate([(states[0], months[-14], months[-3]), (states[1], months[-26], months[-3])], 1):
        m = measures[0]
        va, fa = cell(state, a, "updated", m["column"])
        vb, fb = cell(state, b, "updated", m["column"])
        cases.append({"id": f"C{i:02d}", "type": "comparison", "state": state, "measure": m["key"], "report": "updated",
                      "period_from": a, "period_to": b, "expected_from_text": va, "expected_to_text": vb,
                      "expected_difference": int(vb) - int(va), "row_filters": [fa, fb],
                      "note": "expected_difference is this builder's subtraction of the two cells, not a published figure"})
    blank = next(((r, m) for m in measures for r in rows if r[m["column"]].strip() == "" and r[ds["status_field"]] in ds["status_values"]), None)
    if blank:
        r, m = blank
        report = ds["status_values"][r[ds["status_field"]]]
        value, filt = cell(r[ds["state_field"]], r[ds["period_field"]], report, m["column"])
        cases.append({"id": "M01", "type": "missing", "state": r[ds["state_field"]], "period": r[ds["period_field"]], "report": report,
                      "measure": m["key"], "expected_value_text": value, "row_filter": filt,
                      "expected_behavior": "shown as published; no number invented; skipped by change()"})
    for i, q in enumerate(REFUSALS, 1):
        cases.append({"id": f"R{i:02d}", "type": "refusal", "question": q, "expected_behavior": "fixed refusal"})
    return {"reviewed": False, "dataset": ds["id"], "source_file": meta.get("file_name", ""), "retrieved": meta.get("retrieved", ""),
            "provenance": "Expected values copied by eval/build_data_cases.py from cells of the saved CSV; not from the tool's output. "
                          "DRAFT: not yet reviewed by the author.", "cases": cases}


def main() -> None:
    out = build()
    cases_path().write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(f"wrote {cases_path()} ({len(out['cases'])} cases, reviewed: false)")


if __name__ == "__main__":
    main()
