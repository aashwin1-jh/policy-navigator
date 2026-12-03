"""Check the data cases by code. No model call, so it is free.

    NAV_REPO=hhs_medicaid python -m eval.run_data_eval

Numeric fidelity: for each lookup, comparison and missing-cell case, the value the tool shows equals the cell the
case was copied from. Refusal accuracy: each causal, predictive or advice question gets the fixed refusal.
"""
import json
import re

from eval.build_data_cases import cases_path
from src import config, data_query as dq


def _row(dataset, case, period):
    rows = dq.query(dataset, case["measure"], [case["state"]], period, period, case["report"])["rows"]
    return rows[0] if len(rows) == 1 else None


def _figures(text):
    return [n.replace(",", "") for n in re.findall(r"(?<![\d-])\d[\d,]{2,}(?![\d-])", text)]


def check(dataset: str, case: dict) -> list:
    """Problems with one case (empty = pass)."""
    problems = []
    if case["type"] == "refusal":
        reply = dq.ask(case["question"], dataset)
        return [] if reply == {"kind": "refused", "message": dq.CAUSAL_REFUSAL} else [f"not refused: got {reply['kind']}"]
    if case["type"] in ("lookup", "missing"):
        row = _row(dataset, case, case["period"])
        if row is None:
            return ["the query did not return exactly one row"]
        if row["value_text"] != case["expected_value_text"]:
            problems.append(f"shows {row['value_text']!r}, the file has {case['expected_value_text']!r}")
        text = dq.statement(row)
        if case["type"] == "lookup" and _figures(text) != [case["expected_value_text"]]:
            problems.append(f"the statement's figures {_figures(text)} are not exactly the cell")
        if case["type"] == "missing":
            if row["value"] is not None or _figures(text):
                problems.append("a number was shown for a cell that has none")
            if dq.change(row, row) is not None:
                problems.append("change() calculated from a missing value")
        return problems
    a, b = _row(dataset, case, case["period_from"]), _row(dataset, case, case["period_to"])
    if a is None or b is None:
        return ["the query did not return exactly one row per month"]
    if (a["value_text"], b["value_text"]) != (case["expected_from_text"], case["expected_to_text"]):
        problems.append(f"shows {a['value_text']!r} and {b['value_text']!r}, the file has {case['expected_from_text']!r} and {case['expected_to_text']!r}")
    ch = dq.change(a, b)
    if ch is None or ch["difference"] != case["expected_difference"]:
        problems.append("the calculated difference does not match the two cells")
    elif dq.CALCULATED not in dq.change_statement(ch):
        problems.append("the difference is not labelled as calculated")
    return problems


def run() -> dict:
    spec = json.loads(cases_path().read_text())
    results = [{"id": c["id"], "type": c["type"], "problems": check(spec["dataset"], c)} for c in spec["cases"]]
    numeric = [r for r in results if r["type"] != "refusal"]
    refusals = [r for r in results if r["type"] == "refusal"]
    rate = lambda rs: None if not rs else round(100 * sum(not r["problems"] for r in rs) / len(rs), 1)  # noqa: E731
    return {"reviewed": spec["reviewed"], "dataset": spec["dataset"], "source_file": spec["source_file"], "cases": len(results),
            "numeric_fidelity": rate(numeric), "numeric_cases": len(numeric), "refusal_accuracy": rate(refusals),
            "refusal_cases": len(refusals), "failures": [r for r in results if r["problems"]]}


def main() -> None:
    res = run()
    out = config.DATA_DIR / "data_eval_results.json"
    out.write_text(json.dumps(res, indent=1) + "\n")
    if not res["reviewed"]:
        print("DRAFT: the cases have not been reviewed by the author, so do not quote these numbers.")
    print(f"{res['cases']} cases on {res['dataset']} ({res['source_file']})")
    print(f"Numeric fidelity: {res['numeric_fidelity']}% ({res['numeric_cases']} cases)")
    print(f"Refusal accuracy: {res['refusal_accuracy']}% ({res['refusal_cases']} cases)")
    for f in res["failures"]:
        print(f"  FAILED {f['id']}: {'; '.join(f['problems'])}")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
