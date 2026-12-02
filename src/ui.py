"""Streamlit pieces shared by the pages: showing a response, the live-features sidebar and its
per-session question budget, and the Summarize button.

PUBLIC paths (Find, saved summaries, examples) import no API library. Anything that calls a model
is imported inside the live-only branch, after the visitor has unlocked it.
"""
import os

import streamlit as st

from src import config
from src.live_gate import MAX_LIVE_QUESTIONS, live_available, lookup, password_ok, remaining
from src.render import answer_markdown, as_of_line, md, shown_passages, status_label
from src.status import status_of


def show_response(resp: dict) -> None:
    """The answer with its citations beside the original source passages."""
    st.caption(f"Router: **{resp['category']}**. {md(resp['reason'])}")
    st.subheader(status_label(resp))
    if resp["status"] == "compared":  # a code-made comparison: full width, nothing else to show beside it
        st.markdown(md(resp["message"]))
        return
    left, right = st.columns(2)
    with left:
        st.markdown(answer_markdown(resp))
        if resp["status"] == "answered" and as_of_line():
            st.caption(as_of_line())
        if resp["status"] == "refused":
            st.caption("The tool shows the passages and declines to interpret.")
        for note in resp.get("warnings", []):
            st.caption(f"Note: {md(note)}")
        if resp["status"] == "withheld":
            st.caption("A verifier check failed twice, so the draft answer was not shown. Problems: " + md("; ".join(resp["problems"][:2])))
    with right:
        st.markdown("**Original source text**")
        passages = shown_passages(resp)
        for p in passages:
            with st.expander(p["label"], expanded=len(passages) == 1):
                st.markdown(f"[Open the source]({p['url']})")
                st.caption("Status: " + md(status_of(p["id"])["label"]))
                st.text(f"{p['heading']}\n{p['text']}")
        if not passages:
            st.write("No passage found.")


# ---- live features (key + password, per-session budget) ---------------------------------------------
def live_left() -> int:
    return remaining(st.session_state.get("live_used", 0))


def spend_one() -> None:
    """Count one live model request against this session's budget."""
    st.session_state["live_used"] = st.session_state.get("live_used", 0) + 1


def prepare_live() -> None:
    """Make the key available to the API client; it is never displayed or logged."""
    os.environ.setdefault("ANTHROPIC_API_KEY", lookup("ANTHROPIC_API_KEY", st.secrets))


def live_sidebar() -> None:
    """Sidebar status and the password box. Live features stay off unless a key AND a password exist."""
    if not live_available(st.secrets):
        st.sidebar.caption("Live features (chat, and summaries for documents without a saved one) are off here: "
                           "no API key and password are configured. Search, saved summaries and examples work.")
        return
    st.sidebar.markdown("**Live features**")
    if st.session_state.get("authed"):
        st.sidebar.caption(f"Unlocked: {live_left()} of {MAX_LIVE_QUESTIONS} model requests left this session. Every one is audit-logged.")
        return
    entered = st.sidebar.text_input("Password", type="password")
    if entered and password_ok(entered, st.secrets):
        st.session_state["authed"] = True
        st.rerun()
    elif entered:
        st.sidebar.error("Wrong password.")


# ---- the Summarize button -----------------------------------------------------------------------------
def summary_button(uid: str, key: str, show: bool = True) -> None:
    """The Summarize button. A saved summary is shown instantly (no API call); one is generated only when
    live features are unlocked. With show=False the caller places summary_view(uid) where it wants it."""
    from src.summary_store import as_response, get_cached  # no model import
    state = f"sum:{uid}"
    if st.button("Summarize", key=f"sumbtn-{key}-{uid}", help="A short cited summary of what this document says", use_container_width=True):
        cached = get_cached(uid)
        if cached:
            st.session_state[state] = {"resp": as_response(cached), "how": f"Saved summary, generated {cached.get('generated_at', '')[:10]}."}
        elif st.session_state.get("authed") and live_left() > 0:
            from src.summarize import get_or_create  # live only: this imports the API library
            prepare_live()
            spend_one()
            with st.spinner("Summarizing and verifying..."):
                try:
                    made = get_or_create(uid, allow_generate=True)
                    st.session_state[state] = {"resp": as_response(made), "how": "Generated just now and saved."}
                except Exception as err:  # type only; never echo request details
                    st.session_state[state] = {"msg": f"The summary could not be generated ({type(err).__name__})."}
        elif st.session_state.get("authed"):
            st.session_state[state] = {"msg": "Question limit reached for this session."}
        else:
            st.session_state[state] = {"msg": "There is no saved summary for this document yet. Unlock live features in the sidebar to generate one."}
    if show:
        summary_view(uid)


def summary_view(uid: str) -> None:
    """Display whatever the Summarize button produced for this document (full width, outside any column)."""
    info = st.session_state.get(f"sum:{uid}")
    if not info:
        return
    if "msg" in info:
        st.info(info["msg"])
        return
    st.caption(f"{info['how']} AI-written from this document's text only and checked by the verifier. Not legal advice.")
    show_response(info["resp"])
