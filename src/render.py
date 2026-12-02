"""Turn a response from src.app.answer_question into Markdown (Streamlit) or HTML (static page).

Pure functions, no model calls. All text from documents is escaped before it goes into HTML.
"""
import html

from src import config

STATUS = {"answered": ("Answered, with citations", "ok"),
          "refused": ("Declined to interpret: shows the passages instead", "warn"),
          "not_addressed": ("These sources do not address this", "warn"),
          "withheld": ("Answer withheld by the verifier", "warn"),
          "out_of_scope": ("Outside the tool's scope", "warn"),
          "compared": ("Compared by code: two dated versions of the regulation", "ok")}


def status_label(resp: dict) -> str:
    return STATUS.get(resp["status"], (resp["status"], ""))[0]


def shown_passages(resp: dict) -> list:
    """The original passages to show beside the answer: the cited ones when answered, else the top few."""
    if resp["status"] == "answered":
        cited = []
        for st in resp["statements"]:
            for c in st["citations"]:
                if c["section_id"] not in cited:
                    cited.append(c["section_id"])
        by_id = {p["id"]: p for p in resp["passages"]}
        return [by_id[i] for i in cited if i in by_id]
    return resp["passages"][:3]


def _citations(st: dict, limit: int = 2) -> list:
    seen, out = set(), []
    for c in st["citations"]:
        key = (c["section_id"], c["cited_text"])
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out[:limit]


def citation_note(c: dict, resp: dict) -> str:
    """What follows 'Source: <title>': the paragraph-level CFR citation (when it can be located) and the
    document's status label. Computed here, in code, so saved answers and summaries get it too."""
    from src import find, pinpoint, status  # no model, no API library
    sid = c.get("section_id") or ""
    bits = []
    if sid.startswith("ecfr-"):
        uid = find.unit_of_section_id(sid)
        try:
            body = find.unit_body(uid)
        except Exception:      # no index available (e.g. a saved example viewed elsewhere)
            body = ""
        if not body:
            body = next((p["text"] for p in resp.get("passages", []) if p["id"] == sid), "")
        cfr = pinpoint.cfr_citation(sid, body, c.get("cited_text", ""))
        if cfr:
            bits.append(cfr)
    if sid:
        bits.append("Status: " + status.status_of(sid)["label"])
    return " · ".join(bits)


def as_of_line() -> str:
    """'Regulation text as of <date>' for the active repository ('' when unknown)."""
    from src import status
    d = status.snapshot_date()
    return f"Regulation text is the eCFR as of {d}. Federal Register and funding notices are as published on the dates shown." if d else ""


def md(text: str) -> str:
    """Escape '$' so Streamlit does not read '$5,000,000 ... $50,000' as a LaTeX formula."""
    return (text or "").replace("$", "\\$")


def answer_markdown(resp: dict) -> str:
    """Statements, each followed by its citation(s), as Markdown."""
    if resp["status"] != "answered":
        return md(resp["message"])
    parts = []
    for i, st in enumerate(resp["statements"], 1):
        quoted = "\n".join(f"> {c['cited_text'].strip()}\n>\n> *Source: {c['document_title']}*"
                           + (f"\n>\n> {note}" if (note := citation_note(c, resp)) else "") for c in _citations(st))
        parts.append(md(f"**{i}.** {st['text']}\n\n{quoted}" if quoted else f"**{i}.** {st['text']}"))
    return "\n\n".join(parts)


def esc(text: str) -> str:
    return html.escape(text or "", quote=True)


def response_html(resp: dict) -> str:
    """One example as HTML: answer with citations on the left, original passages on the right."""
    kind = STATUS.get(resp["status"], ("", ""))[1]
    left = [f'<p class="status {kind}">{esc(status_label(resp))}</p>',
            f'<p class="route">Router: {esc(resp["category"])}. {esc(resp["reason"])}</p>']
    if resp["status"] == "answered":
        for i, st in enumerate(resp["statements"], 1):
            cites = "".join(f'<blockquote>{esc(c["cited_text"].strip())}<cite>Source: {esc(c["document_title"])}</cite>'
                            + (f'<cite>{esc(note)}</cite>' if (note := citation_note(c, resp)) else "") + '</blockquote>'
                            for c in _citations(st))
            left.append(f'<div class="stmt"><p><b>{i}.</b> {esc(st["text"])}</p>{cites}</div>')
    else:
        left.append("<p>" + esc(resp["message"]).replace("\n\n", "</p><p>") + "</p>")
    right = "".join(f'<div class="passage"><h4><a href="{esc(p["url"])}">{esc(p["label"])}</a></h4>'
                    f'<pre>{esc(p["heading"] + chr(10) + p["text"])}</pre></div>' for p in shown_passages(resp))
    return (f'<div class="cols"><div class="left">{"".join(left)}</div>'
            f'<div class="right"><h3>Original source text</h3>{right or "<p>No passage found.</p>"}</div></div>')


PAGE_CSS = """body{font:16px/1.55 system-ui,sans-serif;margin:0;color:#1a1a1a;background:#fff}
main{max-width:70rem;margin:0 auto;padding:1rem}.banner{background:#fff4d6;border-bottom:2px solid #e0b84c;padding:.8rem 1rem;font-weight:600}
h1{margin:.6rem 0}nav a{margin-right:.8rem}.example{border-top:2px solid #ddd;margin-top:2rem;padding-top:1rem}
.group{color:#555;font-size:.85rem;text-transform:uppercase;letter-spacing:.05em}.q{font-size:1.2rem;font-weight:600;margin:.2rem 0 .8rem}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:1.2rem}@media(max-width:800px){.cols{grid-template-columns:1fr}}
.status{display:inline-block;padding:.15rem .6rem;border-radius:4px;font-weight:600;font-size:.9rem}.ok{background:#dcfce7}.warn{background:#ffedd5}
.route{color:#555;font-size:.85rem}.stmt{margin:.6rem 0}blockquote{margin:.3rem 0 .3rem .5rem;padding:.4rem .8rem;border-left:4px solid #93c5fd;background:#f1f6fd}
cite{display:block;font-size:.8rem;color:#555;margin-top:.3rem}.passage{margin-bottom:1rem}.passage h4{margin:.2rem 0;font-size:.9rem}
pre{white-space:pre-wrap;background:#f6f6f6;padding:.6rem;border-radius:6px;max-height:20rem;overflow:auto;font:.85rem/1.45 ui-monospace,monospace}
@media(prefers-color-scheme:dark){body{background:#161616;color:#e8e8e8}.banner{background:#3a321a;border-color:#8a7430}pre{background:#222}blockquote{background:#1d2733}a{color:#8ab4f8}.ok{background:#1d4d2e}.warn{background:#5a3a17}}"""


def page_html(examples: list) -> str:
    """The whole static demo page (one file, no external libraries)."""
    nav = "".join(f'<a href="#{esc(e["id"])}">{esc(e["id"])}</a>' for e in examples)
    body = "".join(f'<section class="example" id="{esc(e["id"])}"><div class="group">{esc(e["group"])}</div>'
                   f'<div class="q">{esc(e["question"])}</div>{response_html(e["response"])}</section>' for e in examples)
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Policy and Funding Navigator: demo</title><style>{PAGE_CSS}</style></head><body>'
            f'<div class="banner">{esc(config.STATIC_DISCLAIMER)}</div><main><h1>Policy &amp; Funding Navigator</h1>'
            f'<p>It restates what public health documents <b>say</b>, with a citation for every statement, and declines to '
            f'interpret. Ten pre-generated examples from public Federal Register, eCFR Title 42 and HHS funding documents.</p>'
            f'<nav>{nav}</nav>{body}</main></body></html>')
