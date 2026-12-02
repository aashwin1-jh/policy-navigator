"""Paragraph-level citations for eCFR text: which paragraph, e.g. (a)(1)(ii), holds the cited words.

Plain code. eCFR paragraphs start with a designator: (a) -> (1) -> (i) -> (A). The walk keeps a stack of
the designators seen so far, so '(2)' under '(b)' is reported as '(b)(2)'. If the cited words cannot be
located, it returns '' and the citation stays at section level: it never guesses a paragraph.
"""
import re

LEAD = re.compile(r"^((?:\([A-Za-z0-9]{1,5}\)\s*)+)")
TOKEN = re.compile(r"\(([A-Za-z0-9]{1,5})\)")
ROMAN = re.compile(r"^(?=[ivxl]+$)(x{0,3})(ix|iv|v?i{0,3})$")
INLINE_FIRST = re.compile(r"^(?:\([A-Za-z0-9]{1,5}\)\s*)+[^()]{0,200}?[.:—-]\s*\((1|i|A)\)\s")  # "(b) Heading. (1) Text..."
SECTION_ID = re.compile(r"^ecfr-(\d+)-\d+:([\d.]+)")


PREV_LETTER = {"i": "h", "v": "u", "x": "w", "l": "k"}  # a lone i/v/x/l is a letter only right after h/u/w/k


def _kind(token: str, stack: list) -> str:
    """letter (a), digit (1), roman (i) or upper (A). `stack` is [(token, kind)]."""
    if token.isdigit():
        return "digit"
    if token.isupper():
        return "upper"
    if ROMAN.match(token):
        if len(token) > 1 or any(k == "roman" for _, k in stack):
            return "roman"                      # 'ii', 'iv', or a roman run is already open
        letters = [t for t, k in stack if k == "letter"]
        if letters and letters[-1] == PREV_LETTER.get(token) and stack[-1][1] == "letter":
            return "letter"                     # (h) then (i): the next letter
        return "roman" if token == "i" and stack else "letter"
    return "letter"


def paragraphs(text: str) -> list:
    """[(designator path such as '(a)(1)', paragraph text)] for a section's text, in order."""
    out, stack = [], []

    def place(token):
        nonlocal stack
        kind = _kind(token, stack)
        for i, (_, k) in enumerate(stack):
            if k == kind:                       # a sibling at that level: close everything below it
                stack = stack[:i]
                break
        stack = stack + [(token, kind)]

    for par in (p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()):
        m = LEAD.match(par)
        if m:
            for token in TOKEN.findall(m.group(1)):
                place(token)
            first = INLINE_FIRST.match(par)     # a first sub-paragraph written on the same line as its parent
            if first:
                kind = "digit" if first.group(1) == "1" else "upper" if first.group(1) == "A" else "roman"
                if all(k != kind for _, k in stack):
                    stack = stack + [(first.group(1), kind)]
        out.append(("".join(f"({t})" for t, _ in stack), par))
    return out


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip().lower()


def locate(section_text: str, cited_text: str) -> str:
    """The designator path of the paragraph where the cited text begins ('' if not found or no designators)."""
    needle = _norm(cited_text)[:80]
    if not needle:
        return ""
    for path, par in paragraphs(section_text):
        if needle in _norm(par) or _norm(par)[:80] in _norm(cited_text):
            return path
    return ""


def cfr_citation(section_id: str, section_text: str = "", cited_text: str = "") -> str:
    """'42 CFR 70.6(a)(1)' for an eCFR section id ('' for anything else)."""
    m = SECTION_ID.match(section_id or "")
    if not m:
        return ""
    return f"{m.group(1)} CFR {m.group(2)}" + (locate(section_text, cited_text) if section_text and cited_text else "")
