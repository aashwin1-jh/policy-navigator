"""The Chat page: a conversation with follow-ups, answered from the documents with citations.
Live only (needs an API key and the password), 5 model requests per session."""
import streamlit as st

from src import config, find
from src.live_gate import MAX_LIVE_QUESTIONS, live_available
from src.render import md
from src.ui import live_left, prepare_live, show_response, spend_one, summary_button

BASE_SCOPES = {"all": ("All documents", None), "policy": ("Policy documents only", "policy"), "funding": ("Funding notices only", "funding")}


def scope_label(option: str) -> str:
    if option.startswith("doc:"):
        units, _ = find.load_units()
        return "Only this document: " + md(units[option[4:]]["label"][:80])
    return BASE_SCOPES[option][0]


def chat_page() -> None:
    if not live_available(st.secrets):
        st.info("Chat needs an API key and a password, and neither is configured here, so it is off. "
                "**Find** (search) and the **Summarize** buttons on saved summaries work without them, and **Examples** shows real answers.")
        return
    if not st.session_state.get("authed"):
        st.info("Enter the password in the sidebar to unlock chat. Find and saved summaries are open to everyone.")
        return
    from src.chat import Chat  # live only: this imports the API library
    chat = st.session_state.setdefault("chat", Chat())
    options = list(BASE_SCOPES) + [f"doc:{u}" for u in st.session_state.get("chat_docs", [])]
    scope = st.selectbox("Ask about", options, format_func=scope_label, key="chat_scope_select")
    if st.button("New conversation", disabled=not chat.turns):
        chat.reset()
        st.rerun()
    for i, turn in enumerate(chat.turns):
        with st.chat_message("user"):
            st.write(turn["question"])
        with st.chat_message("assistant"):
            resp = turn["response"]
            if turn["standalone"] != turn["question"]:
                st.caption(f"Searched for: {md(turn['standalone'])}")
            show_response(resp)
            if resp["status"] == "answered" and resp["statements"][0]["citations"]:
                summary_button(find.unit_of_section_id(resp["statements"][0]["citations"][0]["section_id"]), f"chat{i}")
    left = live_left()
    st.caption("Topics I can help with: " + "; ".join(label for label, _ in config.SCOPE_TOPICS) + ". Anything else is outside what I can do.")
    st.caption(f"{left} of {MAX_LIVE_QUESTIONS} model requests left this session.")
    question = st.chat_input("Ask a question about these documents", disabled=left == 0)
    if left == 0:
        st.error("Question limit reached for this session.")
    if question and left > 0:
        prepare_live()
        spend_one()
        collection = None if scope.startswith("doc:") else BASE_SCOPES[scope][1]
        with st.spinner("Rewriting, routing, searching, answering, verifying..."):
            try:
                chat.ask(question.strip(), collection, scope[4:] if scope.startswith("doc:") else None)
            except Exception as err:  # type only; never echo request details
                st.error(f"The pipeline failed ({type(err).__name__}). Please try again.")
        st.rerun()
