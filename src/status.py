"""The status label printed beside every citation: is this text in force, a final rule, only proposed,
a notice, or a funding notice whose due date has passed? Plain code, no model.

It reads doc_meta.json (written next to the index by `python -m src.split`). When a snapshot has no
metadata for a document the label says so; it never guesses.
"""
import json
from datetime import date

from src import config

_cache = {}
FR_TYPES = {"rule": "final", "proposed rule": "proposed", "notice": "notice"}


def meta_path():
    return config.INDEX_PATH.parent / "doc_meta.json"


def load_meta() -> dict:
    path = meta_path()
    if not path.exists():
        return {}
    key = (str(path), path.stat().st_mtime)
    if _cache.get("key") != key:
        _cache.update(key=key, meta=json.loads(path.read_text()))
    return _cache["meta"]


def snapshot_date() -> str:
    """The newest eCFR 'up to date as of' date in this repository ('' if unknown)."""
    dates = [m.get("as_of", "") for m in load_meta().values() if m.get("source_type") == "ecfr"]
    return max(dates) if dates else ""


def doc_id_of(section_id: str) -> str:
    return (section_id or "").split(":")[0]


def status_of(section_id: str, source_type: str = None, today: date = None) -> dict:
    """{'kind', 'label'} for the document a section belongs to.
    kind: in_force | final | interim_final | proposed | notice | fr_other | funding_open | funding_closed |
          funding_undated | unknown"""
    m = load_meta().get(doc_id_of(section_id), {})
    stype = m.get("source_type") or source_type or ("ecfr" if (section_id or "").startswith("ecfr-") else
                                                    "federal_register" if (section_id or "").startswith("fr-") else
                                                    "funding_notice" if (section_id or "").startswith(("gg-", "pdf-")) else "")
    if stype == "ecfr":
        as_of = m.get("as_of") or m.get("date") or ""
        return {"kind": "in_force", "label": "In force (eCFR" + (f", up to date as of {as_of})" if as_of else ", date not recorded)")}
    if stype == "federal_register":
        doc_type = (m.get("doc_type") or "").strip()
        if not doc_type:
            return {"kind": "unknown", "label": "Federal Register document (type not recorded in this snapshot)"}
        kind = FR_TYPES.get(doc_type.lower(), "fr_other")
        published = f", published {m['date']}" if m.get("date") else ""
        if kind == "final":
            interim = "interim final" in (m.get("action") or "").lower()
            eff = f", effective {m['effective_on']}" if m.get("effective_on") else ""
            return {"kind": "interim_final" if interim else "final",
                    "label": ("Interim final rule" if interim else "Final rule") + published + eff}
        if kind == "proposed":
            closes = f"; comments close {m['comments_close_on']}" if m.get("comments_close_on") else ""
            return {"kind": "proposed", "label": f"PROPOSED rule{published}: not in force{closes}"}
        if kind == "notice":
            return {"kind": "notice", "label": f"Notice{published}"}
        return {"kind": "fr_other", "label": f"Federal Register document ({doc_type}){published}"}
    if stype == "funding_notice":
        due = m.get("due_date") or ""
        if not due:
            return {"kind": "funding_undated", "label": "Funding notice: no application due date in this snapshot"}
        if date.fromisoformat(due) < (today or date.today()):
            return {"kind": "funding_closed", "label": f"Funding notice: the listed due date ({due}) has passed"}
        return {"kind": "funding_open", "label": f"Funding notice: applications due {due} as listed; confirm on Grants.gov"}
    return {"kind": "unknown", "label": "Status not recorded"}


def data_row_label(row: dict) -> str:
    """The label beside a value from a data table: 'preliminary report', 'updated report' or 'status not recorded',
    read from the publisher's own flag, plus what a blank or non-numeric cell is. Never guessed."""
    label = row["status"] if row["status"] not in ("preliminary", "updated") else f"{row['status']} report"
    if row["status"] not in ("preliminary", "updated"):
        label = "status not recorded"
    if (row["value_text"] or "").strip() == "":
        label += "; not reported"
    elif row["value"] is None:
        label += "; suppressed or not a number, shown as published"
    return label
