"""The Find page: free keyword search over every document (no model, no key), with a Summarize
button and an 'Ask about this' button on each result."""
import streamlit as st

from src import find
from src.render import md
from src.ui import summary_button, summary_view

EXAMPLE_SEARCHES = ["quarantine", "confidentiality of records", "award ceiling", "70.6", "airline report illness", "eligibility"]
COLLECTIONS = {"All documents": None, "Policy (regulations and notices)": "policy", "Funding notices": "funding"}
TYPES = {"eCFR sections": "ecfr", "Federal Register notices": "federal_register", "Funding notices": "funding_notice"}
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
        c1, c2, _ = st.columns([1.5, 1.7, 1.5])
        with c1:
            summary_button(r["id"], tag, show=False)
        with c2:
            st.button("Ask about this", key=f"ask-{tag}-{r['id']}", on_click=ask_about, args=(r["id"],),
                      help="Chat, limited to this document (needs live features)", use_container_width=True)
        summary_view(r["id"])  # full card width, not inside the narrow button column
        with st.expander("Read the full text"):
            st.text(find.unit_text(r["id"]))


def find_page() -> None:
    s = find.stats()
    plural = {"eCFR section": "eCFR sections", "Federal Register notice": "Federal Register notices", "Funding notice": "Funding notices"}
    st.caption(f"{s['documents']} documents ({', '.join(f'{n} {plural[k]}' for k, n in s['by_type'].items())}), {s['sections']} sections. "
               "Search is free and uses no AI.")
    query = st.text_input("Search the documents", key="find_q", placeholder="e.g. quarantine, award ceiling, 70.6, tuberculosis")
    c1, c2, c3 = st.columns([2, 3, 1.5])
    collection = COLLECTIONS[c1.selectbox("Collection", list(COLLECTIONS))]
    picked = c2.multiselect("Document type", list(TYPES))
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
        st.info("No documents contain those words. Try a shorter or different word, or a section number such as 70.6.")
        return
    shown = st.session_state.get("find_shown", PAGE_SIZE)
    st.write(f"**{len(results)} documents** match" + (f" (showing {min(shown, len(results))})" if len(results) > shown else ""))
    for i, r in enumerate(results[:shown]):
        result_card(r, f"r{i}")
    if len(results) > shown:
        st.button("Show more results", on_click=lambda: st.session_state.update(find_shown=shown + PAGE_SIZE))
