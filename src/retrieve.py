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


def tokenize(text: str) -> list:
    """Lowercase tokens; '70.6' stays whole AND also yields its part number '70', so a question
    about 'Part 70' matches every '§ 70.x' section. Stopwords dropped."""
    out = []
    for t in TOKEN_RE.findall(text.lower()):
        if t in STOPWORDS:
            continue
        out.append(t)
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
        _cache.clear()
        _cache[key] = (secs, BM25Plus([_index_text(s) for s in secs]) if secs else None)
    return _cache[key]


def search(query: str, collection: str = None, k: int = config.TOP_K) -> list:
    """Top-k sections for the query, each with its score; sections with no matching term are omitted."""
    secs, bm25 = _bm25(collection)
    tokens = tokenize(query)
    if not secs or not tokens:
        return []
    scores = bm25.get_scores(tokens)
    ranked = sorted(range(len(secs)), key=lambda i: scores[i], reverse=True)[:k]
    return [{**secs[i], "score": round(float(scores[i]), 3)} for i in ranked if scores[i] > 0]


def main() -> None:
    print("Type a question (empty line to quit).")
    while (q := input("\n> ").strip()):
        for rank, s in enumerate(search(q), 1):
            print(f"{rank}. [{s['score']}] {s['label']}\n   {s['text'][:160].replace(chr(10), ' ')}...")


if __name__ == "__main__":
    main()
