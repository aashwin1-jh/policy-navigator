import json

from src import config, split
from src.ingest_ecfr import parse_part
from src.ingest_fr import clean_fr_text
from src.ingest_funding import _long_date, _money, build_notice, convert_pdfs
from src.textutil import chunk_paragraphs, html_to_text, split_sentences, word_count

ECFR_XML = """<DIV5 N="70" TYPE="PART"><HEAD>PART 70—INTERSTATE QUARANTINE</HEAD>
<DIV8 N="70.1" TYPE="SECTION"><HEAD>§ 70.1 General definitions.</HEAD><P>As used in this part: <I>Director</I> means the CDC Director.</P><CITA>[x]</CITA></DIV8>
<DIV8 N="70.2" TYPE="SECTION"><HEAD>§ 70.2 [Reserved]</HEAD><P>[Reserved]</P></DIV8></DIV5>"""


def test_ecfr_parse_keeps_section_numbers_and_headings():
    head, secs = parse_part(ECFR_XML)
    assert head.startswith("PART 70") and secs[0]["number"] == "70.1"
    assert secs[0]["heading"] == "§ 70.1 General definitions."
    assert secs[0]["text"] == "As used in this part: Director means the CDC Director."  # citation note dropped


def test_fr_text_cleaner_unwraps_lines_and_removes_html_and_email_junk():
    raw = ('<html><head><title>x</title></head><body><pre>\n\n[FR Doc No: 2026-1]\n\n-----------------------------------------------\n\n'
           'SUMMARY: The agency will\nmeet on Monday. Write to <a href="/cdn-cgi/l/email-protection#ab"><span>[email&#160;protected]</span></a>.\n\n'
           'Background\n\nSecond paragraph.</pre></body></html>')
    out = clean_fr_text(raw)
    assert out == "SUMMARY: The agency will meet on Monday. Write to [email address omitted].\n\nBackground\n\nSecond paragraph."


def test_chunks_never_cut_mid_sentence_and_respect_abbreviations():
    sentences = [f"Sentence number {i} mentions the U.S. Department of Health and Human Services, see Pub. L. 99-1." for i in range(60)]
    chunks = chunk_paragraphs([" ".join(sentences)], target=120, max_words=200)
    assert len(chunks) > 3
    for c in chunks:
        assert c.rstrip().endswith("99-1.") and c.startswith("Sentence number")   # every chunk is whole sentences
    assert split_sentences("See Sec. 5 of the U.S. Code. Then stop.") == ["See Sec. 5 of the U.S. Code.", "Then stop."]


def test_html_to_text_keeps_lists_and_paragraphs():
    assert html_to_text("<p>One.</p><ul><li>a</li><li>b</li></ul>") == "One.\n\n- a\n- b"
    assert html_to_text("<p>One.</p><p>Two.</p>") == "One.\n\nTwo."


def test_split_ecfr_one_section_per_cfr_section_with_label():
    doc = {"id": "ecfr-42-70", "collection": "policy", "source_type": "ecfr", "title": "42 CFR Part 70 - Interstate Quarantine",
           "date": "2026-11-25", "url": "u", "sections": parse_part(ECFR_XML)[1]}
    secs = split.split_document(doc)
    assert [s["id"] for s in secs] == ["ecfr-42-70:70.1", "ecfr-42-70:70.2"]
    assert secs[0]["label"] == "42 CFR Part 70 - Interstate Quarantine, § 70.1 General definitions. (eCFR, as of 2026-11-25)"


def test_split_federal_register_groups_to_target_size_and_labels_by_heading():
    para = " ".join(["word"] * 120) + "."
    text = "AGENCY: CDC.\n\nBackground\n\n" + "\n\n".join([para] * 6) + "\n\nIII. Legal Authority\n\n" + "\n\n".join([para] * 3)
    doc = {"id": "fr-1", "collection": "policy", "source_type": "federal_register", "title": "T", "date": "2026-01-01", "url": "u", "text": text}
    secs = split.split_document(doc)
    assert all(word_count(s["text"]) <= config.MAX_SECTION_WORDS for s in secs)
    assert secs[0]["heading"] == "Agency"                      # 'AGENCY: CDC.' labels the first section
    assert "III. Legal Authority" in [s["heading"] for s in secs]
    assert not any(s["text"].startswith(("Background", "III. Legal")) for s in secs)  # headings label; they are not text


def test_split_long_ecfr_section_is_chunked_with_part_numbers():
    long_text = "\n\n".join(" ".join(f"w{i}" for i in range(90)) + "." for _ in range(12))
    doc = {"id": "e", "collection": "policy", "source_type": "ecfr", "title": "T", "date": "d", "url": "u",
           "sections": [{"number": "71.51", "heading": "§ 71.51 Dogs.", "text": long_text}]}
    secs = split.split_document(doc)
    assert len(secs) > 1 and secs[1]["id"] == "e:71.51#2" and "(part 2 of" in secs[1]["heading"]


def test_funding_notice_dates_and_money_are_readable():
    assert _long_date("Feb 11, 2027 12:00:00 AM EST") == "February 11, 2027"
    assert _long_date("", "not listed in this synopsis") == "not listed in this synopsis"
    assert _money("5,000,000") == "$5,000,000" and _money("none") == "none" and _money("") == "not listed"
    detail = {"id": 9, "opportunityNumber": "X-1", "opportunityTitle": "Grant", "synopsis": {
        "agencyName": "CDC", "synopsisDesc": "<p>Goal.</p>", "applicantEligibilityDesc": "<p>States.</p>",
        "awardCeilingFormatted": "5,000,000", "responseDate": "Feb 11, 2027 12:00:00 AM EST", "postingDate": "Jan 13, 2022 12:00:00 AM EST",
        "applicantTypes": [{"description": "State governments"}], "fundingInstruments": [{"description": "Grant"}]}}
    notice = build_notice(detail)
    by_head = {s["heading"]: s["text"] for s in notice["sections"]}
    assert "Award ceiling: $5,000,000" in by_head["Award information"]
    assert "Application due date: February 11, 2027" in by_head["Key dates"]
    assert "States." in by_head["Eligibility"] and notice["date"] == "2022-01-13" and notice["url"].endswith("/9")


def make_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream", "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    return (out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF").encode()


def test_pdf_conversion_keeps_pages_and_flags_short_files(tmp_path, monkeypatch, capsys):
    from src import ingest_funding
    monkeypatch.setattr(ingest_funding, "OUT_DIR", tmp_path)
    (tmp_path / "notice.pdf").write_bytes(make_pdf("Eligibility: states only. " * 30))
    (tmp_path / "scan.pdf").write_bytes(make_pdf("tiny"))
    (tmp_path / "sources.csv").write_text("file,title,url\nnotice.pdf,My Notice,https://grants.example/1\n")
    convert_pdfs()
    out = capsys.readouterr().out
    doc = json.loads((tmp_path / "notice.json").read_text())
    assert doc["title"] == "My Notice" and doc["url"].endswith("/1") and doc["sections"][0]["heading"] == "Page 1"
    assert "scan.pdf" in out and "FEWER THAN 500" in out.split("scan.pdf")[1] and "FEWER" not in out.split("scan.pdf")[0]
