"""The Data page: what states reported, from a saved public data file. Code only: no model, no API key, no password.

It shows cells from the file with their status labels. It never says why a number changed. A regulation can be
shown beside the chart only when the user picks one; the page never chooses a section itself.
"""
import pandas as pd
import streamlit as st

from src import config, data_chart, data_query as dq, find, status
from src.render import md

NO_SECTION = "(none)"
REPORT_LABELS = {"latest": "Updated report where one exists, otherwise preliminary", "preliminary": "Preliminary reports only",
                 "updated": "Updated reports only", "both": "Both reports"}


def regulation_choices() -> dict:
    """{unit id: label} of the regulation sections in this repository (empty if it has no index)."""
    if not config.INDEX_PATH.exists():
        return {}
    units, _ = find.load_units()
    return {uid: u["label"] for uid, u in units.items() if u["source_type"] == "ecfr"}


def chosen_regulation(uid: str):
    """The section the user picked: its label, text, status label and date. Never called with a section the page chose."""
    units, _ = find.load_units()
    unit = units[uid]
    return {"id": uid, "label": unit["label"], "url": unit["url"], "date": unit["date"], "text": find.unit_text(uid),
            "status": status.status_of(uid)["label"]}


def data_page() -> None:
    sets = dq.datasets()
    ds = sets[0] if len(sets) == 1 else st.selectbox("Dataset", sets, format_func=lambda d: d["title"])
    if not dq.available(ds["id"]):
        st.info(f"The data file has not been downloaded yet. Run `python -m src.ingest_data --repo {config.REPO['id']}`.")
        return
    _, meta = dq.load(ds["id"])
    st.caption(f"**{md(ds['title'])}** ({md(ds['publisher'])}). {meta['rows']:,} rows, months {dq.period_label(meta['oldest_period'])} to "
               f"{dq.period_label(meta['newest_period'])}; retrieved {meta['retrieved']}; publisher's last update "
               f"{(meta.get('modified') or 'not recorded')[:10]}. [Dataset page]({ds['landing_page']}). Free: no AI is used on this page.")
    known, names, months = dq.measures(ds["id"]), dq.states(ds["id"]), dq.periods(ds["id"])
    c1, c2 = st.columns([1, 1.4])
    measure = c1.selectbox("Measure", list(known), format_func=lambda k: known[k]["label"], key="data_measure")
    default_states = [s for s in ds.get("digest_states", []) if s in names][:data_chart.MAX_STATES]
    picked = c2.multiselect("States (up to four)", list(names), default=default_states, format_func=lambda s: f"{names[s]} ({s})",
                            max_selections=data_chart.MAX_STATES, key="data_states")
    start, end = st.select_slider("Months", options=months, value=(months[max(0, len(months) - 24)], months[-1]),
                                  format_func=dq.period_label, key="data_months")
    report = st.radio("Which report", list(REPORT_LABELS), format_func=REPORT_LABELS.get, horizontal=True, key="data_report",
                      help="States send a preliminary count for each month and later an updated one. Both are in the file.")
    if not picked:
        st.info("Choose at least one state.")
        return
    result = dq.query(ds["id"], measure, picked, start, end, report)
    regs = regulation_choices()
    beside = st.selectbox("Show a regulation beside this (optional; you choose the section)", [NO_SECTION] + list(regs),
                          format_func=lambda u: u if u == NO_SECTION else md(regs[u][:110]), key="data_section") if regs else NO_SECTION
    left, right = st.columns([1.7, 1]) if beside != NO_SECTION else (st.container(), None)
    with left:
        st.image(data_chart.line_chart(result), use_container_width=True)
        st.caption(dq.FIXED_NOTE)
    if right is not None:
        reg = chosen_regulation(beside)
        with right:
            st.markdown(f"**{md(reg['label'])}**")
            st.caption(f"Status: {md(reg['status'])} · document date {reg['date'] or 'not recorded'} · [source]({reg['url']})")
            st.info(dq.BESIDE_NOTE)
            with st.container(height=380):
                st.text(reg["text"])
    st.markdown("#### What was reported")
    for s in dq.statements(result):
        st.markdown(("- " if s["kind"] == "reported" else "- *Calculated:* ") + md(s["text"]))
    st.caption(md(dq.cite(result["citation"])))
    table = pd.DataFrame([{"State": r["state_name"], "Month": dq.period_label(r["period"]), "Value as published": r["value_text"],
                           "Status": dq.status_text(r), "Final report": r["final_report"], "Publisher's footnote": r["footnotes"]}
                          for r in result["rows"]])
    with st.expander(f"Table: {len(table)} rows, every cell as published", expanded=False):
        st.dataframe(table, hide_index=True, use_container_width=True)
    for note in result["notes"][:6]:
        st.caption("Note: " + md(note))
    if len(result["notes"]) > 6:
        st.caption(f"...and {len(result['notes']) - 6} more cells without a number; see the table.")
    st.markdown("#### Ask about this data")
    asked = st.text_input("Answered by code, not by AI: it points to the controls above or declines.", key="data_ask",
                          placeholder="e.g. Virginia total enrollment in 2026")
    reply = dq.ask(asked, ds["id"])
    if reply["kind"] == "refused":
        st.warning(reply["message"])
    elif reply["message"]:
        st.info(reply["message"])
