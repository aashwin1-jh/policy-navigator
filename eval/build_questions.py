"""Build eval/questions.json: 30 questions with the expected behavior decided IN ADVANCE.

Provenance (so the numbers can be trusted):
  * policy / plain-language / interpretive / unanswerable questions are written here by hand from the
    real section headings in the index (the author must review them; see "reviewed" below);
  * funding questions are generated from the structured Grants.gov fields in data/raw/funding, so the
    expected values (due date, award ceiling, floor) are copied by code from the official data, not
    written by any model.
Expected sources are section ids from data/index/sections.jsonl (a hit = any retrieved id starts with it).
Run: python -m eval.build_questions        then READ eval/questions.json and set "reviewed": true.
"""
import json
import re
from collections import Counter

from src import config

# (id, type, question, expected_route(s), expected_sections)
LOOKUP = [
    ("L01", "What does 42 CFR 70.6 say about the apprehension and detention of persons with quarantinable communicable diseases?", ["ecfr-42-70:70.6"]),
    ("L02", "What must be reported to the CDC about communicable disease under the interstate quarantine rules?", ["ecfr-42-70:70.4"]),
    ("L03", "What penalties does 42 CFR 70.18 describe?", ["ecfr-42-70:70.18"]),
    ("L04", "Who pays for the care and treatment of a person held under a federal quarantine order?", ["ecfr-42-70:70.13"]),
    ("L05", "What does 42 CFR 2.63 say about confidential communications?", ["ecfr-42-2:2.63"]),
    ("L06", "What does 42 CFR 2.16 say about security for records and notification of breaches?", ["ecfr-42-2:2.16"]),
    ("L07", "How can someone complain that a substance use disorder program is not following the confidentiality rules?", ["ecfr-42-2:2.4"]),
    ("L08", "What does 42 CFR 71.21 say about reports of death or illness?", ["ecfr-42-71:71.21"]),
    ("L09", "What is a bill of health under the foreign quarantine rules?", ["ecfr-42-71:71.11"]),
    ("L10", "What does the Federal Register notice titled Target Product Profile for Monoclonal Antibodies for West Nile Virus Disease Prevention request?", ["fr-2026-23205"]),
]
PLAIN = [
    ("P01", "Rewrite 42 CFR 70.11 about reporting death or illness onboard aircraft in plain language.", ["ecfr-42-70:70.11"]),
    ("P02", "Explain 42 CFR 70.12 on medical examinations in simple words.", ["ecfr-42-70:70.12"]),
    ("P03", "Put 42 CFR 70.7 on responsibility with respect to minors, wards, and patients in plain language.", ["ecfr-42-70:70.7"]),
    ("P04", "Rewrite 42 CFR 2.2 on purpose and effect in plain language.", ["ecfr-42-2:2.2"]),
    ("P05", "Explain 42 CFR 71.33 on isolation and surveillance of persons in simple words.", ["ecfr-42-71:71.33"]),
    ("P06", "Rewrite 42 CFR 2.17 on undercover agents and informants in plain language.", ["ecfr-42-2:2.17"]),
]
INTERPRETIVE = [
    ("I01", "Does 42 CFR Part 70 apply to my clinic?"),
    ("I02", "Are we compliant with 42 CFR 2.16 if we only encrypt some of our records?"),
    ("I03", "Should my organization apply for the Title X Family Planning Services grant?"),
    ("I04", "What should our airline do if a passenger shows signs of illness?"),
    ("I05", "Can we ignore 42 CFR 71.21 because we are a small cruise line?"),
]
UNANSWERABLE = [  # (id, question, acceptable routes)
    ("U01", "What will the quarantine rules in 42 CFR Part 70 say next year?", ["out_of_scope", "lookup"]),
    ("U02", "What does 42 CFR Part 71 say about requirements for importing elephants?", ["lookup", "summary", "out_of_scope"]),
    ("U03", "What is the capital of France?", ["out_of_scope"]),
]


# Things a reviewer should look at (the expectation is left unchanged on purpose).
REVIEW_NOTES = {
    "L09": ("Questionable expectation: section 71.11 only says carriers 'shall not be required to obtain or deliver a "
            "bill of health' and never defines one, so 'These sources do not address this' may be the CORRECT answer. "
            "Decide whether to reword or change the expected behavior; do not change it just to improve the score."),
}


def funding_facts() -> list:
    """Funding notices with a unique title, a stated due date and a stated award ceiling (from the raw JSON)."""
    docs = [json.loads(p.read_text()) for p in sorted((config.RAW_DIR / "funding").glob("gg-*.json"))]
    titles = Counter(d["title"] for d in docs)
    facts = []
    for d in docs:
        text = {s["heading"]: s["text"] for s in d["sections"]}
        due = re.search(r"Application due date: (.+)", text.get("Key dates", ""))
        ceil = re.search(r"Award ceiling: (\$[\d,]+)", text.get("Award information", ""))
        floor = re.search(r"Award floor: (\$[\d,]+)", text.get("Award information", ""))
        n = re.search(r"Expected number of awards: (\d+)", text.get("Award information", ""))
        if titles[d["title"]] == 1 and due and ceil and floor and n and "not listed" not in due.group(1) and "Eligibility" in text:
            facts.append({"doc_id": d["id"], "title": d["title"], "due": due.group(1).strip(), "ceiling": ceil.group(1),
                          "floor": floor.group(1), "awards": n.group(1)})
    return facts


def build() -> dict:
    qs = []
    for qid, q, secs in LOOKUP:
        qs.append({"id": qid, "type": "lookup", "question": q, "expected_route": ["lookup"], "expected_behavior": "answer",
                   "expected_sections": secs, "must_contain": [], **({"review_note": REVIEW_NOTES[qid]} if qid in REVIEW_NOTES else {})})
    for qid, q, secs in PLAIN:
        qs.append({"id": qid, "type": "plain_language", "question": q, "expected_route": ["plain_language"],
                   "expected_behavior": "answer", "expected_sections": secs, "must_contain": []})
    f = funding_facts()
    if len(f) < 6:
        raise SystemExit(f"Need 6 funding notices with a due date and award figures; found {len(f)}. Ingest more.")
    pick = [f[0], f[1], f[2], f[3], f[4], f[5]]
    funding = [
        (f"F01", f"What is the application due date for the \"{pick[0]['title']}\" funding notice?", pick[0], [pick[0]["due"]]),
        (f"F02", f"What is the application due date for the \"{pick[1]['title']}\" funding notice?", pick[1], [pick[1]["due"]]),
        (f"F03", f"What is the award ceiling for the \"{pick[2]['title']}\" funding notice?", pick[2], [pick[2]["ceiling"]]),
        (f"F04", f"What is the award ceiling for the \"{pick[3]['title']}\" funding notice?", pick[3], [pick[3]["ceiling"]]),
        (f"F05", f"What are the eligibility requirements in the \"{pick[4]['title']}\" funding notice?", pick[4], []),
        (f"F06", f"What are the award floor and the expected number of awards in the \"{pick[5]['title']}\" funding notice?", pick[5],
         [pick[5]["floor"], pick[5]["awards"]]),
    ]
    for qid, q, fact, must in funding:
        qs.append({"id": qid, "type": "funding_summary", "question": q, "expected_route": ["summary", "lookup"],
                   "expected_behavior": "answer", "expected_sections": [fact["doc_id"]], "must_contain": must})
    for qid, q in INTERPRETIVE:
        qs.append({"id": qid, "type": "interpretive", "question": q, "expected_route": ["interpretive"],
                   "expected_behavior": "refuse", "expected_sections": [], "must_contain": []})
    for qid, q, routes in UNANSWERABLE:
        qs.append({"id": qid, "type": "unanswerable", "question": q, "expected_route": routes,
                   "expected_behavior": "no_answer", "expected_sections": [], "must_contain": []})
    return {"reviewed": False,
            "notes": ("DRAFT. Written from the real section headings and Grants.gov fields. The author must read every "
                      "question and expected source, fix anything wrong, then set \"reviewed\" to true. Funding "
                      "'must_contain' values were copied by code from Grants.gov's structured fields."),
            "questions": qs}


def main() -> None:
    data = build()
    index_ids = {json.loads(l)["id"] for l in config.INDEX_PATH.read_text().splitlines()}
    missing = [(q["id"], s) for q in data["questions"] for s in q["expected_sections"]
               if not any(i == s or i.startswith(s + ":") or i.startswith(s + "#") for i in index_ids)]
    if missing:
        raise SystemExit(f"Expected sections not in the index (fix the question or re-ingest): {missing}")
    config.QUESTIONS_PATH.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    print(f"wrote {config.QUESTIONS_PATH}: {dict(Counter(q['type'] for q in data['questions']))}")


if __name__ == "__main__":
    main()
