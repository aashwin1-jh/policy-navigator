"""The About page of a finished product (a repository with no AI features): what each page does, where the data
comes from, and its limits. Counts and dates are read from the saved files, so the page cannot drift from them."""
import re

import streamlit as st

from src import config, data_query as dq, find, status

ON_TOPIC = re.compile(r"medicaid|\bCHIP\b|children's health insurance", re.I)


def facts() -> dict:
    """The figures the page states, computed from the saved index and data files."""
    units, _ = find.load_units()
    notices = [u for u in units.values() if u["source_type"] == "federal_register"]
    dates = sorted(u["date"] for u in notices if u["date"])
    sets = [(ds, dq.load(ds["id"])[1]) for ds in dq.datasets() if dq.available(ds["id"])]
    return {"sections": sum(u["source_type"] == "ecfr" for u in units.values()), "notices": len(notices),
            "notices_on_topic": sum(bool(ON_TOPIC.search(u["title"])) for u in notices),
            "first_notice": dates[0] if dates else "", "last_notice": dates[-1] if dates else "",
            "as_of": status.snapshot_date(), "title": config.REPO["ecfr"]["title"],
            "parts": ", ".join(str(p) for p in config.REPO["ecfr"]["parts"]), "datasets": sets}


def about_text() -> str:
    f = facts()
    pages = ["| **Find** | Searches the documents by words or section number and shows each one's full text and source link |"]
    sources = [f"- **Regulations:** {f['sections']} sections from {f['title']} CFR Parts {f['parts']} (eCFR, as of {f['as_of'] or 'date not recorded'}).",
               f"- **Federal Register:** {f['notices']} documents from the Centers for Medicare & Medicaid Services, "
               f"published {f['first_notice']} to {f['last_notice']}."]
    limits = [f"- Only {f['notices_on_topic']} of the {f['notices']} Federal Register documents name Medicaid or CHIP in their title. "
              "The source covers all of CMS, so some are about Medicare or are general information-collection notices."]
    if f["datasets"]:
        pages.append("| **Data** | Shows what states reported, for up to four states, as a chart, a table and statements with their source |")
        for ds, meta in f["datasets"]:
            sources.append(f"- **State data:** [{ds['title']}]({ds['landing_page']}), {ds['publisher']}: {meta['rows']:,} rows, "
                           f"months {dq.period_label(meta['oldest_period'])} to {dq.period_label(meta['newest_period'])}, "
                           f"retrieved {meta['retrieved']}.")
        limits.append("- State figures are as reported to CMS and can be revised. Each is labelled preliminary or updated, and a blank "
                      "cell is shown as not reported. Differences between months are calculated by this tool, not published figures.")
    pages += ["| **Compare** | Shows how one regulation section's text differs between two dates |",
              "| **Digest** | Charts of the documents held and the reported figures |"]
    limits = ["- This is a snapshot. The documents and data do not update automatically; check the linked source before relying on them.",
              "- Search can miss documents that use different words. A result list is not a complete list of the rules that apply."] + limits + [
              "- Compare needs a connection to ecfr.gov for dates that are not already downloaded.",
              "- The tool does not interpret, advise, predict or explain why a figure changed. It does not use AI."]
    return ("This tool shows what public Medicaid and CHIP documents say and what states reported to CMS.\n\n"
            "| Page | What it does |\n|---|---|\n" + "\n".join(pages)
            + "\n\n#### Sources\n" + "\n".join(sources) + "\n\n#### Limits\n" + "\n".join(limits))


def product_about() -> None:
    st.markdown(about_text())
