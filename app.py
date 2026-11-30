"""Policy & Funding Navigator: Streamlit app.

FIND (public, free): search every document, read the full text, and click Summarize for a saved,
verified summary. No API key. CHAT and summaries for documents without a saved one are LIVE
features: they need an API key AND a password (st.secrets or environment) and are limited to 5
model requests per session. EXAMPLES, EVALUATION and ABOUT are saved files only.
Run: streamlit run app.py
"""
import json

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from src import config
from src.ui import live_sidebar, show_response
from src.ui_chat import chat_page
from src.ui_find import find_page

st.set_page_config(page_title="Policy & Funding Navigator", page_icon="📜", layout="wide")
PAGES = ["Find", "Chat", "Examples", "Evaluation", "About"]
GROUPS = ["Policy", "Funding", "Refusals", "Not found"]


# ---- data ----------------------------------------------------------------------------------------
@st.cache_data
def load_json(path: str, mtime: float):
    with open(path) as fh:
        return json.load(fh)


def read(path):
    """Parsed JSON, or None if the file does not exist yet."""
    return load_json(str(path), path.stat().st_mtime) if path.exists() else None


# ---- examples (pre-generated answers) --------------------------------------------------------------
def examples_page() -> None:
    examples = read(config.EXAMPLES_PATH)
    if not examples:
        st.info("No examples yet. Run `python -m eval.run_eval` then `python -m src.build_site`.")
        return
    for tab, group in zip(st.tabs(GROUPS), GROUPS):
        with tab:
            items = [e for e in examples if e["group"] == group]
            if items:
                chosen = st.selectbox("Example question", items, format_func=lambda e: e["question"], key=f"pick-{group}")
                show_response(chosen["response"])


# ---- evaluation ------------------------------------------------------------------------------------
def evaluation_page() -> None:
    res = read(config.EVAL_JSON_PATH)
    if not res:
        st.info("No evaluation yet. Run `python -m eval.run_eval`.")
        return
    if not res.get("reviewed"):
        st.warning("Unreviewed draft: the question set has not yet been reviewed by the author, so do not quote these numbers.")
    show = lambda v: "n/a" if v is None else f"{v}%"  # noqa: E731
    st.caption(f"{res['question_count']} questions: {res['counts']['answerable']} answerable, "
               f"{res['counts']['interpretive']} interpretive, {res['counts']['unanswerable']} unanswerable. "
               "These measure question answering; the Find page and the Summarize button are not part of this evaluation.")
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


# ---- about -----------------------------------------------------------------------------------------
def about_page() -> None:
    st.markdown("""**It restates what public health documents say. It never interprets.** Questions like "Does this apply to my
clinic?" get a refusal that shows the relevant passages and says a qualified person must decide.

| Feature | What it does | Needs the API? |
|---|---|---|
| **Find** | Keyword search over every document, exact section jump (`70.6`), read the full text | No (free, public) |
| **Summarize** | A short cited summary of one document, checked by the verifier. Saved ahead of time | Only to create a new one |
| **Chat** | Ask questions and follow-ups, optionally about one document; every answer is cited | Yes (password, 5 requests per session) |
| **Examples** | Real pre-generated answers, including refusals | No |

| Layer | What it does |
|---|---|
| 1. Only the retrieved text | The answering model sees only the passages found by search (or the one document you chose), never its own memory of the law |
| 2. Cite everything | Claude's Citations feature attaches the exact source text to each statement; uncited statements are dropped |
| 3. Check, then refuse | A verifier checks numbers, dates and must/may/shall against the source; a router sends interpretive and out-of-scope questions to safe fallbacks |""")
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
page = st.sidebar.radio("Page", PAGES, key="page")
st.warning(config.DISCLAIMER)
_ = {"Find": find_page, "Chat": chat_page, "Examples": examples_page, "Evaluation": evaluation_page, "About": about_page}[page]()  # assigned so Streamlit does not print None
live_sidebar()  # drawn AFTER the page so its request counter is never a click behind
