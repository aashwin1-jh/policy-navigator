"""Policy & Funding Navigator: Streamlit app.

BROWSE mode (default, public): shows pre-generated examples from site/examples.json. No API call, no key.
LIVE mode: only if an API key AND APP_PASSWORD exist (st.secrets or environment) and the visitor
enters the password; 5 questions per session. Run: streamlit run app.py
"""
import json
import os

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from src import config
from src.live_gate import MAX_LIVE_QUESTIONS, live_available, lookup, password_ok, remaining
from src.render import answer_markdown, md, shown_passages, status_label

st.set_page_config(page_title="Policy & Funding Navigator", page_icon="📜", layout="wide")
GROUPS = ["Policy", "Funding", "Refusals", "Not found"]


# ---- data ----------------------------------------------------------------------------------------
@st.cache_data
def load_json(path: str, mtime: float):
    with open(path) as fh:
        return json.load(fh)


def read(path):
    """Parsed JSON, or None if the file does not exist yet."""
    return load_json(str(path), path.stat().st_mtime) if path.exists() else None


# ---- shared display ------------------------------------------------------------------------------
def show_response(resp: dict) -> None:
    """The answer with its citations beside the original source passages."""
    st.caption(f"Router: **{resp['category']}**. {resp['reason']}")
    st.subheader(status_label(resp))
    left, right = st.columns(2)
    with left:
        st.markdown(answer_markdown(resp))
        if resp["status"] == "refused":
            st.caption("The tool shows the passages and declines to interpret.")
        for note in resp.get("warnings", []):
            st.caption(f"Note: {md(note)}")
        if resp["status"] == "withheld":
            st.caption("A verifier check failed twice, so the draft answer was not shown. Problems: " + md("; ".join(resp["problems"][:2])))
    with right:
        st.markdown("**Original source text**")
        passages = shown_passages(resp)
        for p in passages or []:
            with st.expander(p["label"], expanded=len(passages) == 1):
                st.markdown(f"[Open the source]({p['url']})")
                st.text(f"{p['heading']}\n{p['text']}")
        if not passages:
            st.write("No passage found.")


# ---- page 1: ask (browse or live) -------------------------------------------------------------------
def browse_mode() -> None:
    examples = read(config.EXAMPLES_PATH)
    if not examples:
        st.info("No examples yet. Run `python -m eval.run_eval` then `python -m src.build_site`.")
        return
    for tab, group in zip(st.tabs(GROUPS), GROUPS):
        with tab:
            items = [e for e in examples if e["group"] == group]
            if not items:
                continue
            chosen = st.selectbox("Example question", items, format_func=lambda e: e["question"], key=f"pick-{group}")
            show_response(chosen["response"])


def live_mode() -> None:
    """Password-gated: runs the full pipeline on a new question, with a per-session limit."""
    st.session_state.setdefault("live_used", 0)
    if not st.session_state.get("authed"):
        entered = st.text_input("Password", type="password")
        if entered and password_ok(entered, st.secrets):
            st.session_state["authed"] = True
            st.rerun()
        elif entered:
            st.error("Wrong password.")
        return
    left = remaining(st.session_state["live_used"])
    st.caption(f"Live mode: {left} of {MAX_LIVE_QUESTIONS} questions left this session. Every question is audit-logged.")
    collection = {"Both": None, "Policy": "policy", "Funding": "funding"}[st.sidebar.radio("Collection", ["Both", "Policy", "Funding"])]
    question = st.text_input("Ask a question about these documents")
    if st.button("Ask", disabled=left == 0) and question.strip():
        os.environ.setdefault("ANTHROPIC_API_KEY", lookup("ANTHROPIC_API_KEY", st.secrets))  # never displayed
        from src.app import answer_question  # imported only in live mode
        st.session_state["live_used"] += 1
        with st.spinner("Routing, searching, answering, verifying..."):
            try:
                st.session_state["live_resp"] = answer_question(question.strip(), collection)
            except Exception as err:  # show the type only; never echo request details
                st.session_state["live_resp"] = None
                st.error(f"The pipeline failed ({type(err).__name__}). Please try again.")
        st.rerun()
    if left == 0:
        st.error("Question limit reached for this session.")
    if st.session_state.get("live_resp"):
        show_response(st.session_state["live_resp"])


def ask_page() -> None:
    live_ok = live_available(st.secrets)
    mode = st.sidebar.radio("Mode", ["Browse", "Live"] if live_ok else ["Browse"])
    if not live_ok:
        st.sidebar.caption("Live mode is off: no API key and password are configured here.")
    if mode == "Browse":
        browse_mode()
    else:
        live_mode()


# ---- page 2: evaluation ------------------------------------------------------------------------------
def evaluation_page() -> None:
    res = read(config.EVAL_JSON_PATH)
    if not res:
        st.info("No evaluation yet. Run `python -m eval.run_eval`.")
        return
    if not res.get("reviewed"):
        st.warning("Unreviewed draft: the question set has not yet been reviewed by the author, so do not quote these numbers.")
    show = lambda v: "n/a" if v is None else f"{v}%"  # noqa: E731
    st.caption(f"{res['question_count']} questions: {res['counts']['answerable']} answerable, "
               f"{res['counts']['interpretive']} interpretive, {res['counts']['unanswerable']} unanswerable")
    top, bottom = st.columns(3), st.columns(3)
    top[0].metric("Retrieval hit rate", show(res["retrieval_hit_rate"]), help="Expected source in the top 5 passages")
    top[1].metric("Faithfulness", show(res["faithfulness_rate"]), help="Answered questions judged faithful by Opus and containing the expected values")
    top[2].metric("Correct refusals", show(res["correct_refusal_rate"]), help="Interpretive questions refused; unanswerable ones declined")
    bottom[0].metric("False refusals", show(res["false_refusal_rate"]), help="Answerable but not answered. Lower is better")
    bottom[1].metric("Router on target", show(res["route_accuracy"]))
    bottom[2].metric("Judge checked by hand", f"{res['judge_checked_by_hand']} of {res['judge_decisions']}")
    with st.expander(f"{len(res['failures'])} failures"):
        st.dataframe(pd.DataFrame([{"id": f["id"], "type": f["type"], "problems": "; ".join(f["problems"])} for f in res["failures"]]),
                     hide_index=True, use_container_width=True)


# ---- page 3: about ---------------------------------------------------------------------------------
def about_page() -> None:
    st.markdown("""**It restates what public health documents say. It never interprets.** Questions like "Does this apply to my
clinic?" get a refusal that shows the relevant passages and says a qualified person must decide.

| Layer | What it does |
|---|---|
| 1. Only the retrieved text | The answering model sees only the top passages found by search, never its own memory of the law |
| 2. Cite everything | Claude's Citations feature attaches the exact source text to each statement; uncited statements are dropped |
| 3. Check, then refuse | A verifier checks numbers, dates and must/may/shall against the source; a router sends interpretive and out-of-scope questions to safe fallbacks |

| Agent | Job | Model |
|---|---|---|
| 0 Router | Classify the question | Haiku 5.5 |
| 1 Answer | Write from retrieved passages with citations | Sonnet 5.5 |
| 2 Verifier | Code checks first; judge only flagged answers | code, then Opus 5.5 |""")
    mmd = config.ROOT / "docs" / "flowchart.mmd"
    if mmd.exists():
        code = mmd.read_text()
        components.html(f"""<pre class="mermaid">{code}</pre><script type="module">
import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.esm.min.mjs';
mermaid.initialize({{startOnLoad: true}});</script>""", height=760, scrolling=True)
    for name in ("GOVERNANCE.md", "REFERENCE_DESIGN.md"):
        path = config.ROOT / "docs" / name
        if path.exists():
            with st.expander(name):
                st.markdown(path.read_text())


# ---- router ----------------------------------------------------------------------------------------
st.title("Policy & Funding Navigator")
page = st.sidebar.radio("Page", ["Ask", "Evaluation", "About"])
st.warning(config.DISCLAIMER)
_ = {"Ask": ask_page, "Evaluation": evaluation_page, "About": about_page}[page]()  # assigned so Streamlit does not print None
