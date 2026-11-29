"""Small text helpers shared by ingestion and splitting. Plain code."""
import re

from bs4 import BeautifulSoup, NavigableString

_BLOCKS = ["p", "div", "ul", "ol", "table", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "br"]
_LINE_BREAKS = {"tr", "br"}
# Abbreviations that end in a period but do not end a sentence.
_ABBREV = re.compile(r"\b(?:U\.S|Sec|No|Nos|Inc|Dr|Mr|Ms|e\.g|i\.e|vs|etc|Pub|Stat|Fed|Reg|Part|CFR)\.$")


def html_to_text(html: str) -> str:
    """HTML fragment to readable plain text (paragraph and list breaks kept)."""
    soup = BeautifulSoup(html or "", "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    for li in soup.find_all("li"):
        li.insert(0, NavigableString("- "))
        li.append(NavigableString("\n"))
    for tag in soup.find_all(_BLOCKS):  # paragraph-level blocks get a blank line, line-level ones a break
        tag.append(NavigableString("\n" if tag.name in _LINE_BREAKS else "\n\n"))
    lines = [re.sub(r"[ \t ]+", " ", ln).strip() for ln in soup.get_text("").splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def word_count(text: str) -> int:
    return len(text.split())


def split_sentences(text: str) -> list:
    """Split at sentence ends, not after common abbreviations. Never cuts mid-sentence."""
    parts, buf = [], ""
    for piece in re.split(r"(?<=[.!?])\s+(?=[A-Z(\"“§\d])", text.strip()):
        buf = f"{buf} {piece}".strip() if buf else piece
        if not _ABBREV.search(buf):
            parts.append(buf)
            buf = ""
    if buf:
        parts.append(buf)
    return parts


def chunk_paragraphs(paragraphs: list, target: int, max_words: int) -> list:
    """Group paragraphs into chunks of about `target` words. A paragraph longer than
    `max_words` is split at sentence boundaries; nothing is ever cut mid-sentence."""
    units = []
    for p in paragraphs:
        if word_count(p) <= max_words:
            units.append(p)
            continue
        cur = ""
        for s in split_sentences(p):
            if cur and word_count(cur) + word_count(s) > target:
                units.append(cur)
                cur = s
            else:
                cur = f"{cur} {s}".strip()
        if cur:
            units.append(cur)
    chunks, cur = [], []
    for u in units:
        if cur and word_count(" ".join(cur)) + word_count(u) > target:
            chunks.append("\n\n".join(cur))
            cur = []
        cur.append(u)
    if cur:
        chunks.append("\n\n".join(cur))
    return chunks
