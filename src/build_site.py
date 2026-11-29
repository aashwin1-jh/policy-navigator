"""B11: build the pre-generated examples (site/examples.json) and the static page (docs/index.html).

The page needs no API key and has no running cost. Examples reuse answers already produced by the
evaluation run (eval/responses.json) when available, so what you publish is what you measured;
--fresh re-runs the pipeline instead (spends API credit).
Run: python -m src.build_site [--fresh]
"""
import argparse
import json

from src import config
from src.render import page_html

# (question id in eval/questions.json, group shown in the app). 4 policy, 3 funding, 2 refusals, 1 not found.
CHOSEN = [("L01", "Policy"), ("P01", "Policy"), ("L05", "Policy"), ("L08", "Policy"),
          ("F01", "Funding"), ("F03", "Funding"), ("F06", "Funding"),
          ("I01", "Refusals"), ("I03", "Refusals"), ("U02", "Not found")]
RESPONSES = config.ROOT / "eval" / "responses.json"


def build_examples(fresh: bool = False) -> list:
    questions = {q["id"]: q for q in json.loads(config.QUESTIONS_PATH.read_text())["questions"]}
    cached = {e["id"]: e["response"] for e in json.loads(RESPONSES.read_text())} if RESPONSES.exists() and not fresh else {}
    examples = []
    for qid, group in CHOSEN:
        q = questions[qid]
        resp = cached.get(qid)
        if resp is None:
            from src.app import answer_question  # imported here: only needed when generating
            resp = answer_question(q["question"])
        examples.append({"id": qid, "group": group, "question": q["question"], "response": resp})
    return examples


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fresh", action="store_true", help="re-run the pipeline instead of reusing eval/responses.json")
    args = parser.parse_args()
    examples = build_examples(args.fresh)
    config.EXAMPLES_PATH.parent.mkdir(parents=True, exist_ok=True)
    config.EXAMPLES_PATH.write_text(json.dumps(examples, indent=2, ensure_ascii=False))
    config.STATIC_PAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
    config.STATIC_PAGE_PATH.write_text(page_html(examples))
    print(f"wrote {config.EXAMPLES_PATH} and {config.STATIC_PAGE_PATH} ({len(examples)} examples)")


if __name__ == "__main__":
    main()
