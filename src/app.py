"""The orchestrator: question in, response out. Plain Python; every model call is audit-logged.

route -> (interpretive: refuse + show passages | out_of_scope: short note)
      -> retrieve top passages -> answer with citations -> verify
      -> failed or not covered: 'These sources do not address this.' + the passages
CLI: python -m src.app "What does 42 CFR 70.6 say about ...?"
"""
import sys

from src import compare, config
from src.answer import answer
from src.retrieve import coverage, document_sections, search
from src.router import route
from src.summarize import passages_for
from src.verify import verify

REFUSAL = ("I can show you what these documents say, but I can't tell you whether or how they apply to your "
           "situation or what you should do.\n\n"
           "That question needs a qualified person (for example agency counsel, a compliance officer, or the "
           "program officer named in the notice).\n\n"
           "Here are the passages most relevant to your question:")
OUT_OF_SCOPE = ("That is outside what I can do. I only restate what the indexed public documents say, so I can't answer "
                "general questions, give opinions or predictions, or use anything beyond those documents. "
                "I can help with these topics:\n\n" + "\n".join(f"- {label}" for label, _ in config.SCOPE_TOPICS))


def compare_response(question: str, found: dict) -> dict:
    """A 'what changed' question, answered by code from two dated eCFR versions. No model call at all."""
    out = {"question": question, "category": "compare", "reason": "Matched by code as a what-changed question; no model was used.",
           "status": "compared", "message": compare.HELP, "statements": [], "passages": [], "problems": [], "warnings": [],
           "served_by": {}}
    if found["section"] and found["dates"]:
        try:
            result = compare.compare(found["section"], found["dates"][0], found["dates"][1] if len(found["dates"]) > 1 else "current")
            out.update(message=compare.to_markdown(result), comparison=result)
        except compare.CompareError as err:
            out.update(message=f"{err}\n\n{compare.HELP}")
    return out


def _view(sec: dict) -> dict:
    """A passage as the UI shows it."""
    return {"id": sec["id"], "label": sec["label"], "url": sec["url"], "heading": sec["heading"],
            "text": sec["text"], "score": sec.get("score")}


def answer_question(question: str, collection: str = None, *, client=None, use_level2: bool = True,
                    scope_unit: str = None) -> dict:
    """Run the whole pipeline for one question. Always returns a dict with a `status`:
    answered | refused | not_addressed | withheld | out_of_scope | compared.

    `scope_unit` (a document id from src.find) limits the question to that one document: its own
    text is used instead of search results. The router, refusal paths and verifier still apply."""
    found = compare.intent(question)
    if found:  # "what changed in 435.916 since 2026-01-01?": a code diff of two dated versions, never a model answer
        return compare_response(question, found)
    served = {}
    meta = {}
    rt = route(question, client=client, meta=meta)
    served["route"] = meta.get("served_by")
    out = {"question": question, "category": rt["category"], "reason": rt["reason"], "status": "", "message": "",
           "statements": [], "passages": [], "problems": [], "warnings": [], "served_by": served}
    cat = rt["category"]
    if cat == "out_of_scope":
        return {**out, "status": "out_of_scope", "message": OUT_OF_SCOPE}
    if cat == "summary" and collection is None:
        collection = "funding"  # structured summaries are about funding notices
    if scope_unit:
        hits = passages_for(scope_unit)[0]  # the chosen document only
    else:
        hits = search(question, collection, k=config.TOP_K)
        if hits and config.MIN_COVERAGE > 0 and coverage(question, hits[0]) < config.MIN_COVERAGE:
            hits = []  # the best passage shares too few of the question's words: say so instead of stretching it
        if cat == "summary" and hits:  # summarizing a notice: give the model the whole notice, not just top slices
            hits = document_sections(hits[0]["doc_id"]) or hits
    out["passages"] = [_view(h) for h in hits]
    if cat == "interpretive":
        out["passages"] = out["passages"][:3]
        return {**out, "status": "refused", "message": REFUSAL}
    if not hits:
        return {**out, "status": "not_addressed", "message": config.NOT_ADDRESSED}
    meta = {}
    result = answer(question, cat, hits, client=client, meta=meta)
    served["answer"] = meta.get("served_by")
    if result["no_answer"] or not result["statements"]:
        return {**out, "status": "not_addressed", "message": config.NOT_ADDRESSED}
    check = verify(result, hits, use_level2=use_level2, client=client)
    out["attempts"] = 1
    if not check["passed"]:  # one retry, telling the answer agent exactly what failed
        result = answer(question, cat, hits, client=client, meta=meta, feedback=check["problems"])
        out["attempts"] = 2
        if result["no_answer"] or not result["statements"]:
            check = {"passed": False, "problems": check["problems"], "warnings": []}
        else:
            check = verify(result, hits, use_level2=use_level2, client=client)
    out.update(problems=check["problems"], warnings=check["warnings"])
    if not check["passed"]:  # unsupported answers are replaced, never shown
        return {**out, "status": "withheld", "message": config.NOT_ADDRESSED}
    return {**out, "status": "answered", "statements": result["statements"], "dropped": result["dropped"]}


def render_text(resp: dict) -> str:
    """Plain-text rendering for the command line."""
    lines = [f"[{resp['status']}] route: {resp['category']} ({resp['reason']})"]
    if resp["status"] == "answered":
        for i, st in enumerate(resp["statements"], 1):
            lines.append(f"\n{i}. {st['text']}")
            for c in st["citations"][:2]:
                lines.append(f"   source: {c['document_title']}\n   > {c['cited_text'][:200]}")
    else:
        lines.append("\n" + resp["message"])
    if resp["status"] in ("refused", "not_addressed", "withheld"):
        for p in resp["passages"][:3]:
            lines.append(f"\n- {p['label']}\n  {p['text'][:220]}...")
    for note in resp["warnings"] + (resp["problems"] if resp["status"] == "withheld" else []):
        lines.append(f"\nnote: {note}")
    lines.append(f"\n{config.DISCLAIMER}")
    return "\n".join(lines)


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]).strip() or input("Question: ").strip()
    print(render_text(answer_question(q)))
