"""The digest: a PowerPoint deck and a PDF of what is in the repository, built from saved files only.

No model call, no API key, no cost: it uses the index, the status metadata, the saved verified summaries
and any saved "what changed" comparisons. Every slide and page carries the as-of date and the disclaimer,
and every statement taken from a summary keeps its quoted source text, because exports get forwarded
without the tool around them. Charts show only structured data (counts, award ceilings, due dates).

    python -m src.digest                 # writes digest.pptx and digest.pdf to the repository's output folder
"""
import io
import re
from datetime import date

from src import compare, config, data_chart, data_query, find, status
from src.summary_store import get_cached

BLUE, GRAY, INK, MUTED = "#257de0", "#9c9c9c", "#191919", "#666666"
CEILING_RE = re.compile(r"Award ceiling:\s*\$([\d,]+)")
MAX_FR, MAX_FUNDING, MAX_STATEMENTS = 6, 10, 3


def _short(text: str, n: int) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def _first_statements(uid: str) -> list:
    """Up to three statements from the saved, verified summary, each with its quoted source text."""
    saved = get_cached(uid)
    if not saved or saved.get("status") != "verified":
        return []
    out = []
    for st in saved["statements"][:MAX_STATEMENTS]:
        cit = st["citations"][0] if st.get("citations") else None
        if cit:
            out.append({"text": st["text"], "quote": _short(cit["cited_text"], 260), "source": cit.get("document_title", "")})
    return out


def collect_data() -> list:
    """One query result per dataset in the repository: the digest measure for the digest states over the newest months.
    Empty when the repository lists no dataset or its file has not been downloaded."""
    out = []
    for ds in data_query.datasets():
        if not data_query.available(ds["id"]) or not ds.get("digest_states"):
            continue
        months = data_query.periods(ds["id"])[-int(ds.get("digest_months", 24)):]
        measure = ds.get("digest_measure") or ds["measures"][0]["key"]
        out.append(data_query.query(ds["id"], measure, ds["digest_states"][:data_chart.MAX_STATES], months[0], months[-1]))
    return out


def collect(today: date = None) -> dict:
    """Everything the digest shows, as plain data (tested without building any file)."""
    today = today or date.today()
    units, _ = find.load_units()
    meta = status.load_meta()
    by_type = {}
    for u in units.values():
        by_type[u["source_name"]] = by_type.get(u["source_name"], 0) + 1
    notices = sorted((u for u in units.values() if u["source_type"] == "federal_register"), key=lambda u: u["date"], reverse=True)
    fr = [{"title": u["title"], "date": u["date"], "url": u["url"], "status": status.status_of(u["id"], today=today)["label"],
           "statements": _first_statements(u["id"])} for u in notices[:MAX_FR]]
    funding = []
    for u in units.values():
        if u["source_type"] != "funding_notice":
            continue
        m = CEILING_RE.search(find.unit_text(u["id"]))
        funding.append({"title": u["title"], "url": u["url"], "due": meta.get(u["id"], {}).get("due_date", ""),
                        "ceiling": int(m.group(1).replace(",", "")) if m else None,
                        "status": status.status_of(u["id"], today=today)})
    funding.sort(key=lambda f: (f["due"] == "", f["due"]))
    changes = []
    for title, section, dates in compare.saved():
        try:
            changes.append(compare.compare(section, dates[0], dates[-1], title=title))
        except compare.CompareError:
            pass
    data = collect_data()
    retrieved = ", ".join(sorted({r["citation"]["retrieved"] for r in data if r["citation"]["retrieved"]}))
    return {"data": data, "repo": config.REPO["name"], "repo_id": config.REPO["id"], "generated": today.isoformat(),
            "as_of": status.snapshot_date(), "documents": len(units), "by_type": by_type, "federal_register": fr,
            "funding": funding[:MAX_FUNDING], "funding_total": len(funding), "changes": changes,
            "footer": f"As of {status.snapshot_date() or today.isoformat()} · generated {today.isoformat()}"
                      + (f" · data retrieved {retrieved}" if retrieved else "") + f" · {config.DISCLAIMER}"}


# ---- charts (static images: one series each, so no legend; values are labeled on the marks) ---------------
def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "axes.edgecolor": "#d0d0d0", "axes.labelcolor": MUTED,
                         "xtick.color": MUTED, "ytick.color": INK, "axes.spines.top": False, "axes.spines.right": False})
    return plt


def _png(fig) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight", facecolor="white")
    _plt().close(fig)
    return buf.getvalue()


def chart_types(d: dict) -> bytes:
    plt = _plt()
    names, counts = list(d["by_type"]), list(d["by_type"].values())
    fig, ax = plt.subplots(figsize=(7, 0.7 * len(names) + 1.2))
    bars = ax.barh(names, counts, color=BLUE, height=0.5)
    ax.bar_label(bars, padding=4, color=INK)
    ax.invert_yaxis()
    ax.set_xlabel("Documents")
    ax.spines["left"].set_visible(False)
    ax.tick_params(left=False)
    ax.set_title(f"{d['documents']} documents in this collection", loc="left", color=INK, fontweight="bold")
    return _png(fig)


def chart_ceilings(d: dict):
    rows = [f for f in d["funding"] if f["ceiling"]]
    if not rows:
        return None
    plt = _plt()
    rows = sorted(rows, key=lambda f: f["ceiling"], reverse=True)
    fig, ax = plt.subplots(figsize=(11, 0.5 * len(rows) + 1.3))
    bars = ax.barh([_short(f["title"], 52) for f in rows], [f["ceiling"] for f in rows], color=BLUE, height=0.55)
    ax.bar_label(bars, labels=[f"${f['ceiling']:,}" for f in rows], padding=4, color=INK, fontsize=10)
    ax.invert_yaxis()
    ax.set_xlim(0, max(f["ceiling"] for f in rows) * 1.25)
    ax.xaxis.set_major_formatter(lambda v, _: f"${v / 1e6:g}M" if v >= 1e6 else f"${v / 1e3:g}K" if v else "$0")
    ax.set_xlabel("Award ceiling stated in the notice (US dollars)")
    ax.spines["left"].set_visible(False)
    ax.tick_params(left=False)
    ax.set_title("Award ceiling per funding notice", loc="left", color=INK, fontweight="bold")
    return _png(fig)


def chart_deadlines(d: dict, today: date = None):
    rows = [f for f in d["funding"] if f["due"]]
    if not rows:
        return None
    plt = _plt()
    import matplotlib.dates as mdates
    today = today or date.fromisoformat(d["generated"])
    fig, ax = plt.subplots(figsize=(11, 0.5 * len(rows) + 1.5))
    for i, f in enumerate(rows):
        due = date.fromisoformat(f["due"])
        past = due < today
        ax.plot([due], [i], marker="o" if not past else "X", markersize=9, color=GRAY if past else BLUE, linestyle="none")
        ax.annotate(f"{due.isoformat()}{' (passed)' if past else ''}", (due, i), xytext=(9, 0), textcoords="offset points",
                    va="center", fontsize=10, color=MUTED if past else INK)
    ax.axvline(today, color=MUTED, linewidth=1, linestyle="--")
    ax.annotate(f"today {today.isoformat()}", (today, -0.7), fontsize=9, color=MUTED, ha="center")
    ax.set_yticks(range(len(rows)), [_short(f["title"], 52) for f in rows])
    ax.set_ylim(len(rows) - 0.5, -1.1)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %Y"))
    ax.margins(x=0.18)
    ax.grid(axis="x", color="#ececec")
    ax.spines["left"].set_visible(False)
    ax.tick_params(left=False)
    ax.set_title("Application due date listed in each funding notice", loc="left", color=INK, fontweight="bold")
    return _png(fig)


# ---- PowerPoint -------------------------------------------------------------------------------------------
def to_pptx(d: dict) -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    ink, muted = RGBColor(0x19, 0x19, 0x19), RGBColor(0x66, 0x66, 0x66)

    def text(slide, x, y, w, h, value, size=16, bold=False, color=ink):
        tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.text = value
        for p in tf.paragraphs:
            for r in p.runs:
                r.font.size, r.font.bold, r.font.color.rgb = Pt(size), bold, color
        return tf

    def slide(title):
        s = prs.slides.add_slide(prs.slide_layouts[6])
        text(s, 0.6, 0.4, 12.1, 0.9, title, 28, True)
        text(s, 0.6, 6.95, 12.1, 0.4, d["footer"], 9, False, muted)
        return s

    def picture(s, png, box_w=12.1, box_h=5.3, x=0.6, y=1.45):
        """Place a chart inside the content box, scaled to fit both ways (never past the slide edge)."""
        from PIL import Image as PILImage
        w, h = PILImage.open(io.BytesIO(png)).size
        scale = min(box_w / w, box_h / h)
        s.shapes.add_picture(io.BytesIO(png), Inches(x), Inches(y), width=Inches(w * scale), height=Inches(h * scale))

    def para(tf, value, size=13, bold=False, color=ink, italic=False):
        p = tf.add_paragraph()
        r = p.add_run()
        r.text = value
        r.font.size, r.font.bold, r.font.italic, r.font.color.rgb = Pt(size), bold, italic, color
        return p

    s = slide(f"Document digest: {d['repo']}")
    tf = text(s, 0.6, 1.6, 12.1, 4.5, f"{d['documents']} public documents: " + ", ".join(f"{n} {k}s" for k, n in d["by_type"].items()), 20)
    para(tf, "")
    para(tf, "This digest restates what the documents say. It does not say what they mean for any person or organization.", 16)
    para(tf, "Every statement is followed by the source text it rests on. Charts show only figures stated in the documents.", 16)
    para(tf, "")
    para(tf, f"Regulation text: eCFR as of {d['as_of'] or 'date not recorded'}. Generated {d['generated']}.", 14, color=muted)

    s = slide("What the repository holds")
    picture(s, chart_types(d), box_w=9.5, box_h=4.6)

    if d["federal_register"]:
        s = slide("Newest Federal Register documents")
        tf = text(s, 0.6, 1.4, 12.1, 5.4, "", 12)
        for n in d["federal_register"]:
            para(tf, f"{n['date']}  ·  {_short(n['title'], 95)}", 16, True)
            para(tf, f"{n['status']}  ·  {_short(n['url'], 150)}", 10, color=muted)
            para(tf, "", 6)
        for n in [n for n in d["federal_register"] if n["statements"]][:3]:
            s = slide(_short(n["title"], 70))
            tf = text(s, 0.6, 1.4, 12.1, 5.4, f"{n['status']}  ·  {n['url']}", 11, color=muted)
            for st in n["statements"]:
                para(tf, "")
                para(tf, _short(st["text"], 300), 17)
                para(tf, f"Source text: “{st['quote']}”", 12, italic=True, color=muted)

    for title, png in (("Funding notices: award ceilings", chart_ceilings(d)), ("Funding notices: due dates", chart_deadlines(d))):
        if png:
            s = slide(title)
            picture(s, png)
            s.notes_slide.notes_text_frame.text = "\n".join(f"{f['title']}: {f['url']}" for f in d["funding"])

    for r in d.get("data", []):
        s = slide(f"Reported data: {r['measure']['label']}")
        picture(s, data_chart.line_chart(r, width=12, height=4.6), box_h=4.7)
        cit = r["citation"]   # the short form fits the slide; the full filter is in the speaker notes
        text(s, 0.6, 6.2, 12.1, 0.7, f"{data_query.FIXED_NOTE} Source: {cit['title']}, {cit['publisher']}. "
             f"Retrieved {cit['retrieved'] or 'date not recorded'}. {cit['landing_page']}", 9, False, muted)
        s.notes_slide.notes_text_frame.text = "\n".join(st["text"] for st in data_query.statements(r)) + "\n" + data_query.cite(r["citation"])

    for c in d["changes"]:
        s = slide(f"What changed: {c['title']} CFR {c['section']}")
        tf = text(s, 0.6, 1.4, 12.1, 5.4, f"Text on {c['from']} compared with {c['to']} (by code, from two dated eCFR versions)", 13, color=muted)
        if c["identical"]:
            para(tf, "The text of this section is the same on both dates.", 16)
        for ch in c["changes"][:3]:
            para(tf, "")
            para(tf, f"{ch['type'].title()}: {c['title']} CFR {c['section']}{ch['where_new'] or ch['where_old']}", 14, True)
            if ch["old"]:
                para(tf, f"{c['from']}: “{_short(ch['old'], 240)}”", 11, italic=True)
            if ch["new"]:
                para(tf, f"{c['to']}: “{_short(ch['new'], 240)}”", 11, italic=True)
        if len(c["changes"]) > 3:
            para(tf, f"…and {len(c['changes']) - 3} more differences. Full list: {c['url_to']}", 11, color=muted)

    s = slide("How to read this digest")
    tf = text(s, 0.6, 1.5, 12.1, 5, "Statements come from summaries that passed the tool's checks: every statement cited, numbers, dates and must/may/shall matched against the source.", 15)
    for line in ("Status labels (in force, final rule, proposed rule, notice, due date passed) come from the publishers' own metadata.",
                 "A due date marked passed is compared with the date this digest was generated, not with today.",
                 "The repository is a snapshot. Check the linked source before relying on any date or amount.",
                 config.DISCLAIMER):
        para(tf, "")
        para(tf, line, 15)
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


# ---- PDF --------------------------------------------------------------------------------------------------
def to_pdf(d: dict) -> bytes:
    from xml.sax.saxutils import escape

    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import inch
    from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer

    base = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=base["Title"], fontSize=20, alignment=0, spaceAfter=10)
    h2 = ParagraphStyle("h2", parent=base["Heading2"], fontSize=14, spaceBefore=14, spaceAfter=6)
    body = ParagraphStyle("body", parent=base["BodyText"], fontSize=10.5, leading=14)
    small = ParagraphStyle("small", parent=body, fontSize=8.5, leading=11, textColor=MUTED)
    quote = ParagraphStyle("quote", parent=body, fontSize=9.5, leading=12.5, leftIndent=14, textColor="#333333")

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(MUTED)
        canvas.drawString(0.75 * inch, 0.5 * inch, _short(d["footer"], 135))
        canvas.drawRightString(letter[0] - 0.75 * inch, 0.5 * inch, f"Page {doc.page}")
        canvas.restoreState()

    def image(png, width=6.6):
        from reportlab.lib.utils import ImageReader
        w, h = ImageReader(io.BytesIO(png)).getSize()
        return Image(io.BytesIO(png), width=width * inch, height=width * inch * h / w)

    def link(url, label=None):
        return f'<link href="{escape(url)}" color="blue">{escape(label or url)}</link>'

    flow = [Paragraph(escape(f"Document digest: {d['repo']}"), h1),
            Paragraph("This digest restates what the documents say. It does not say what they mean for any person or organization. "
                      "Every statement is followed by the source text it rests on.", body),
            Paragraph(escape(f"Regulation text: eCFR as of {d['as_of'] or 'date not recorded'}. Generated {d['generated']}."), small),
            Spacer(1, 10), image(chart_types(d), 5.6)]
    if d["federal_register"]:
        flow.append(Paragraph("Newest Federal Register documents", h2))
        for n in d["federal_register"]:
            flow.append(Paragraph(f"<b>{escape(n['date'])}</b> · {link(n['url'], n['title'])}", body))
            flow.append(Paragraph(escape(n["status"]), small))
            for st in n["statements"]:
                flow.append(Paragraph(escape(st["text"]), body))
                flow.append(Paragraph(escape(f"Source text: “{st['quote']}”"), quote))
            flow.append(Spacer(1, 6))
    if d["funding"]:
        flow += [PageBreak(), Paragraph(f"Funding notices ({len(d['funding'])} of {d['funding_total']} shown)", h2)]
        for png in (chart_ceilings(d), chart_deadlines(d)):
            if png:
                flow += [image(png), Spacer(1, 10)]
        for f in d["funding"]:
            ceiling = f"${f['ceiling']:,}" if f["ceiling"] else "no ceiling stated"
            flow.append(Paragraph(f"{link(f['url'], f['title'])}: {escape(ceiling)}. {escape(f['status']['label'])}.", body))
    for r in d.get("data", []):
        flow += [PageBreak(), Paragraph(escape(f"Reported data: {r['measure']['label']}"), h2), image(data_chart.line_chart(r)),
                 Spacer(1, 6), Paragraph(escape(data_query.FIXED_NOTE), body)]
        for st in data_query.statements(r):
            flow.append(Paragraph(escape(st["text"]), body))
        cit = r["citation"]
        flow.append(Paragraph(escape(data_query.cite(cit).rsplit(" ", 1)[0]) + " " + link(cit["landing_page"]), small))
    for c in d["changes"]:
        cite = f"{c['title']} CFR {c['section']}"
        flow.append(Paragraph(escape(f"What changed: {cite}"), h2))
        flow.append(Paragraph(f"Text on {link(c['url_from'], c['from'])} compared with {link(c['url_to'], c['to'])}, by code.", small))
        if c["identical"]:
            flow.append(Paragraph("The text of this section is the same on both dates.", body))
        for ch in c["changes"]:
            flow.append(Paragraph(escape(f"{ch['type'].title()}: {cite}{ch['where_new'] or ch['where_old']}"), body))
            if ch["old"]:
                flow.append(Paragraph(escape(f"{c['from']}: “{ch['old']}”"), quote))
            if ch["new"]:
                flow.append(Paragraph(escape(f"{c['to']}: “{ch['new']}”"), quote))
    flow += [Paragraph("How to read this digest", h2),
             Paragraph("Statements come from summaries that passed the tool's checks. Status labels come from the publishers' own metadata. "
                       "A due date marked passed is compared with the date this digest was generated. The repository is a snapshot: "
                       "check the linked source before relying on any date or amount. " + escape(config.DISCLAIMER), body)]
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=letter, leftMargin=0.75 * inch, rightMargin=0.75 * inch, topMargin=0.75 * inch,
                      bottomMargin=0.85 * inch, title=f"Document digest: {d['repo']}").build(flow, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def main() -> None:
    d = collect()
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, data in (("digest.pptx", to_pptx(d)), ("digest.pdf", to_pdf(d))):
        (config.OUTPUT_DIR / f"{config.REPO['id']}_{name}").write_bytes(data)
        print(f"wrote {config.OUTPUT_DIR / (config.REPO['id'] + '_' + name)} ({len(data):,} bytes)")


if __name__ == "__main__":
    main()
