"""The Find page: free keyword search over every document (no model, no key), with a Summarize
button and an 'Ask about this' button on each result."""
import streamlit as st

from src import config, find
from src.live_gate import live_available
from src.render import md
from src.summary_store import get_cached
from src.ui import summary_button, summary_view

DEFAULT_SEARCHES = ["quarantine", "confidentiality of records", "award ceiling", "70.6", "airline report illness", "eligibility"]
EXAMPLE_SEARCHES = config.REPO.get("example_searches") or DEFAULT_SEARCHES      # a repository can list its own
COLLECTIONS = {"All documents": None, "Policy (regulations and notices)": "policy", "Funding notices": "funding"}
TYPES = {"eCFR sections": "ecfr", "Federal Register documents": "federal_register", "Funding notices": "funding_notice"}
TYPE_NAMES = {"eCFR section": "eCFR sections", "Federal Register document": "Federal Register documents", "Funding notice": "Funding notices"}
PAGE_SIZE = 8


def ask_about(uid: str) -> None:
    """Button callback: open the Chat page limited to this document."""
    docs = st.session_state.setdefault("chat_docs", [])
    if uid not in docs:
        docs.append(uid)
    st.session_state["chat_scope_select"] = f"doc:{uid}"
    st.session_state["page"] = "Chat"


def result_card(r: dict, tag: str, exact: bool = False) -> None:
    """One document: label, snippet, and the Read / Summarize / Ask buttons."""
    with st.container(border=True):
        st.markdown(("**Exact section.** " if exact else "") + f"**{md(r['label'])}**")
        meta = f"{r['source_name']} · {r['date'] or 'undated'} · {r['words']:,} words · [source]({r['url']})"
        st.caption(meta + ("" if exact else f" · best match: {md(r['match_heading'][:70])}"))
        if not exact:
            st.markdown(md(r["snippet"]))
        live = live_available(st.secrets)
        c1, c2, _ = st.columns([1.5, 1.7, 1.5])
        if live or get_cached(r["id"]):       # Summarize only where it can show something: a saved summary, or live features
            with c1:
                summary_button(r["id"], tag, show=False)
        if live:                              # "Ask about this" opens Chat, which exists only with live features
            with c2:
                st.button("Ask about this", key=f"ask-{tag}-{r['id']}", on_click=ask_about, args=(r["id"],),
                          help="Chat, limited to this document", use_container_width=True)
        summary_view(r["id"])  # full card width, not inside the narrow button column
        with st.expander("Read the full text"):
            st.text(find.unit_text(r["id"]))


def find_page() -> None:
    s = find.stats()
    counts = ", ".join(f"{n} {TYPE_NAMES[k]}" for k, n in s["by_type"].items())
    if config.LIVE_ENABLED:
        st.caption(f"{s['documents']} documents ({counts}), {s['sections']} sections. Search is free and uses no AI.")
    else:
        st.caption(f"Search {s['documents']} documents ({counts}). Search matches words and section numbers; it does not answer questions.")
    query = st.text_input("Search the documents", key="find_q", placeholder="e.g. " + ", ".join(EXAMPLE_SEARCHES[:4]))
    held = [name for name in TYPES if name in {TYPE_NAMES[k] for k in s["by_type"]}]      # only the document types this repository holds
    if "Funding notices" in held:
        c1, c2, c3 = st.columns([2, 3, 1.5])
        collection = COLLECTIONS[c1.selectbox("Collection", list(COLLECTIONS))]
    else:                                     # one collection only: no collection filter to show
        c2, c3 = st.columns([3, 1.5])
        collection = None
    picked = c2.multiselect("Document type", held)
    newest = c3.selectbox("Sort by", ["Best match", "Newest"]) == "Newest"
    if not query.strip():
        st.write("Try a search:")
        for col, text in zip(st.columns(len(EXAMPLE_SEARCHES)), EXAMPLE_SEARCHES):
            col.button(text, key=f"ex-{text}", on_click=lambda t=text: st.session_state.update(find_q=t))
        return
    exact = find.jump_to_section(query)
    results = [r for r in find.find(query, collection, [TYPES[t] for t in picked] or None, limit=60, newest_first=newest)
               if r["id"] not in {e["id"] for e in exact}]
    for e in exact:
        result_card({**e, "snippet": "", "match_heading": ""}, "exact", exact=True)
    if not results and not exact:
        st.info("No documents contain those words. Try a shorter or different word, or a section number such as " + config.EXAMPLE_SECTION + ".")
        return
    shown = st.session_state.get("find_shown", PAGE_SIZE)
    st.write(f"**{len(results)} documents** match" + (f" (showing {min(shown, len(results))})" if len(results) > shown else ""))
    for i, r in enumerate(results[:shown]):
        result_card(r, f"r{i}")
    if len(results) > shown:
        st.button("Show more results", on_click=lambda: st.session_state.update(find_shown=shown + PAGE_SIZE))
