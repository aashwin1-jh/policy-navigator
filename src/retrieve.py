"""B5: find the top sections for a question with BM25 keyword ranking (rank_bm25).

Chosen over embeddings for the MVP: free, fast, exact for terms like "70.6" or "eligibility",
and easy to debug and explain. Section numbers such as 70.6 stay intact as one token.
Interactive loop: python -m src.retrieve
"""
import json
import re

from rank_bm25 import BM25Plus  # not BM25Okapi: Okapi scores every term 0 on tiny collections

from src import config

STOPWORDS = set("a an the of to in and or for on is are was be as at it its this that these those with by from "
                "what which who whom does do did say says said about under into than then there their".split())
TOKEN_RE = re.compile(r"\d+(?:\.\d+)+|\d+|[a-z]+")
_cache = {}


def stem(word: str) -> str:
    """Very light suffix stripping so 'reported', 'reports' and 'reporting' all match 'report'.
    Numbers and short words are left alone. (A full stemmer is not needed for this MVP.)"""
    if len(word) < 5 or not word.isalpha():
        return word
    for suffix, repl in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)] + repl
    return word


def tokenize(text: str) -> list:
    """Lowercase, lightly stemmed tokens; '70.6' stays whole AND also yields its part number '70',
    so a question about 'Part 70' matches every '§ 70.x' section. Stopwords dropped."""
    out = []
    for t in TOKEN_RE.findall(text.lower()):
        if t in STOPWORDS:
            continue
        out.append(stem(t))
        if "." in t:
            out.append(t.split(".")[0])
    return out


def _index_text(sec: dict) -> list:
    """Heading and title count double: they say what a section is about."""
    return tokenize(f"{sec['title']} {sec['heading']} {sec['heading']} {sec['text']}")


def load_sections() -> list:
    if not config.INDEX_PATH.exists():
        raise FileNotFoundError(f"{config.INDEX_PATH} not found. Run: python -m src.split")
    return [json.loads(line) for line in config.INDEX_PATH.read_text().splitlines() if line.strip()]


def _bm25(collection):
    """Index for one collection (or all), rebuilt only when the index file changes."""
    key = (str(config.INDEX_PATH), config.INDEX_PATH.stat().st_mtime, collection)
    if key not in _cache:
        secs = [s for s in load_sections() if collection in (None, s["collection"])]
        corpus = [_index_text(s) for s in secs]
        _cache.clear()
        _cache[key] = (secs, BM25Plus(corpus) if secs else None, [set(doc) for doc in corpus])
    return _cache[key]


def search(query: str, collection: str = None, k: int = config.TOP_K) -> list:
    """Top-k sections for the query, each with its score; sections with no matching term are omitted."""
    secs, bm25, doc_tokens = _bm25(collection)
    tokens = tokenize(query)
    if not secs or not tokens:
        return []
    scores = bm25.get_scores(tokens)
    wanted = set(tokens)
    # BM25Plus gives every document a small positive score, even one with none of the query words;
    # keep only sections that actually contain at least one of them
    ranked = [i for i in sorted(range(len(secs)), key=lambda i: scores[i], reverse=True) if doc_tokens[i] & wanted][:k]
    return [{**secs[i], "score": round(float(scores[i]), 3)} for i in ranked if scores[i] > 0]


def coverage(query: str, sec: dict) -> float:
    """Share of the question's distinct search words that this section contains (0.0 to 1.0)."""
    wanted = set(tokenize(query))
    return len(wanted & set(_index_text(sec))) / len(wanted) if wanted else 0.0


def document_sections(doc_id: str, limit: int = 8) -> list:
    """The first sections of one document in reading order (a notice's overview, eligibility,
    award and dates), so a summary can see the whole notice, not just the best-matching slices."""
    secs = [s for s in load_sections() if s["doc_id"] == doc_id]
    return secs[:limit]


def main() -> None:
    print("Type a question (empty line to quit).")
    while (q := input("\n> ").strip()):
        for rank, s in enumerate(search(q), 1):
            print(f"{rank}. [{s['score']}] {s['label']}\n   {s['text'][:160].replace(chr(10), ' ')}...")


if __name__ == "__main__":
    main()
