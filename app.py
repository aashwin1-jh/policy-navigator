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
from src.live_gate import live_available
from src.ui import live_sidebar, show_response
from src.ui_chat import chat_page
from src.ui_find import find_page

TITLE = config.REPO.get("app_title") or "Policy & Funding Navigator"   # a repository can name its own app
st.set_page_config(page_title=TITLE, page_icon="📜", layout="wide")
def pages() -> list:
    """Only the pages that have something to show here: nothing is listed that would open onto an 'off' or 'empty' note."""
    out = ["Find"]
    if live_available(st.secrets):                 # Chat needs an API key and a password
        out.append("Chat")
    if config.REPO.get("datasets"):                # a repository that lists a public data table
        out.append("Data")
    out += ["Compare", "Digest"]
    if config.EXAMPLES_PATH.exists():              # saved example answers
        out.append("Examples")
    if config.EVAL_JSON_PATH.exists():             # a saved evaluation run
        out.append("Evaluation")
    return out + ["About"]


PAGES = pages()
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


# ---- compare (what changed): code only, no model -----------------------------------------------------
def compare_page() -> None:
    from datetime import date, timedelta

    from src import compare  # plain code: fetches two dated eCFR versions, no API key
    from src.render import md
    title = config.REPO["ecfr"]["title"]
    st.caption(f"Shows how the text of one section of {title} CFR differs between two dates, paragraph by paragraph, using the eCFR's "
               "version history. It does not say what a difference means. Dates not already downloaded are fetched from ecfr.gov.")
    c1, c2, c3 = st.columns([1.2, 1, 1])
    section = c1.text_input("Section number", placeholder=f"e.g. {config.EXAMPLE_SECTION}", key="cmp_section").strip().lstrip("§ ").strip()
    start = c2.date_input("From", value=date.today() - timedelta(days=365), key="cmp_from")
    current = c3.checkbox("Compare with the current text", value=True, key="cmp_current")
    end = None if current else c3.date_input("To", value=date.today(), key="cmp_to")
    if st.button("Compare", disabled=not section):
        try:
            with st.spinner("Fetching both versions from the eCFR..."):
                st.session_state["cmp_result"] = compare.to_markdown(
                    compare.compare(section, start.isoformat(), end.isoformat() if end else "current"))
        except compare.CompareError as err:
            st.session_state["cmp_result"] = str(err)
    if st.session_state.get("cmp_result"):
        st.markdown(md(st.session_state["cmp_result"]))
    saved = compare.saved()
    if saved:
        st.caption("Already downloaded: " + "; ".join(f"{t} CFR {s} ({', '.join(d)})" for t, s, d in saved))


# ---- digest: PowerPoint and PDF from saved files only ------------------------------------------------
def digest_page() -> None:
    from src import data_chart, digest  # no model, no API library
    funding = " and funding notice charts" if config.REPO.get("grants") else ""
    reported = " and the reported figures for selected states" if config.REPO.get("datasets") else ""
    st.caption(f"Charts of the number of documents held by type{reported}{funding}.")
    if st.button("Show charts"):
        with st.spinner("Building..."):
            st.session_state["digest_data"] = digest.collect()
    data = st.session_state.get("digest_data")
    if data:
        st.image(digest.chart_types(data), width=560)
        for png in (digest.chart_ceilings(data), digest.chart_deadlines(data)):
            if png:
                st.image(png, width=760)
        for result in data.get("data", []):
            st.image(data_chart.line_chart(result), width=760)
        st.caption(data["footer"])


# ---- data: what states reported, from a saved public file (code only) ---------------------------------
def data_page() -> None:
    from src.ui_data import data_page as page  # no model, no API library
    page()


# ---- about -----------------------------------------------------------------------------------------
def about_page() -> None:
    if not config.LIVE_ENABLED:
        from src.ui_about import product_about
        product_about()
        return
    rows = {"Find": "Keyword search over every document, exact section jump, read the full text. Free, no AI",
            "Chat": "Ask questions and follow-ups, optionally about one document; every answer is cited. Needs the password, 5 requests per session",
            "Data": "What states reported in a public data table: chart, table and cited statements. Free, no AI",
            "Compare": "Two dated versions of one regulation section, compared by code. Free, no AI",
            "Digest": "Charts of what this repository holds, from saved files. Free, no AI",
            "Examples": "Real pre-generated answers, including refusals",
            "Evaluation": "The saved evaluation run"}
    table = "\n".join(f"| **{p}** | {rows[p]} |" for p in PAGES if p in rows)
    st.markdown("**It restates what public documents say. It never interprets.** Questions like \"Does this apply to us?\" are "
                "declined, and a qualified person must decide.\n\n| Page | What it does |\n|---|---|\n" + table)
    if "Chat" in PAGES or "Examples" in PAGES:
        st.markdown("""| Layer | What it does |
|---|---|
| 1. Only the retrieved text | The answering model sees only the passages found by search (or the one document you chose), never its own memory of the law |
| 2. Cite everything | Claude's Citations feature attaches the exact source text to each statement; uncited statements are dropped |
| 3. Check, then refuse | A verifier checks numbers, dates and must/may/shall against the source; a router sends interpretive and out-of-scope questions to safe fallbacks |""")
    mmd = config.ROOT / "docs" / "flowchart.mmd"
    if mmd.exists() and config.REPO["default_paths"]:   # the flowchart and the two documents describe the original repository
        code = mmd.read_text()
        components.html(f"""<pre class="mermaid">{code}</pre><script type="module">
import mermaid from 'https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.esm.min.mjs';
mermaid.initialize({{startOnLoad: true}});</script>""", height=760, scrolling=True)
    for name in ("GOVERNANCE.md", "REFERENCE_DESIGN.md"):
        path = config.ROOT / "docs" / name
        if path.exists() and config.REPO["default_paths"]:
            with st.expander(name):
                st.markdown(path.read_text())


# ---- router ----------------------------------------------------------------------------------------
st.title(TITLE)
page = st.sidebar.radio("Page", PAGES, key="page")
st.warning(config.DISCLAIMER)
if config.LIVE_ENABLED:   # a note for people running the project; not shown in a finished product
    st.sidebar.caption(f"Repository: **{config.REPO['name']}** (`{config.REPO['id']}`). Switch with `NAV_REPO=<id>`.")
if page not in PAGES:   # a page that is not offered here (for example Chat without live features)
    page = "Find"
_ = {"Find": find_page, "Chat": chat_page, "Compare": compare_page, "Data": data_page, "Digest": digest_page, "Examples": examples_page, "Evaluation": evaluation_page, "About": about_page}[page]()  # assigned so Streamlit does not print None
live_sidebar()  # drawn AFTER the page so its request counter is never a click behind
