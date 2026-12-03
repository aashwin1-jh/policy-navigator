"""Central settings: model names, paths, switches. Change models here only."""
import os
from pathlib import Path

from src.repository import data_dir, load_active

ROOT = Path(__file__).resolve().parent.parent
REPO = load_active()          # the active document repository (repositories/<NAV_REPO>.yaml)
DATA_DIR = data_dir(REPO)
_OWN = REPO["default_paths"]  # the original corpus keeps its eval and example files where they were

# --- Models (one place to edit) -----------------------------------------------
MODEL_FAST = "claude-haiku-5-5"      # Agent 0: router (quick classification)
MODEL_DEFAULT = "claude-sonnet-5-5"  # Agent 1: cited answers
MODEL_STRONG = "claude-opus-5-5"     # Agent 2 Level 2 (flagged answers) and eval judge

# Server-side refusal fallback (Sonnet/Opus only; Haiku 5.5 has none). The audit log records
# which model really answered. Set False if the API rejects the beta header.
USE_REFUSAL_FALLBACK = True
FALLBACK_MODELS = {MODEL_DEFAULT, MODEL_STRONG}
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MAX_TOKENS = 16000

# --- Retrieval ------------------------------------------------------------------
TOP_K = 5
TARGET_WORDS = 300       # section size goal (200-400 words)
MAX_SECTION_WORDS = 450

# --- Paths (env overrides let tests and demos point elsewhere) -------------------
RAW_DIR = Path(os.getenv("NAV_RAW_DIR", DATA_DIR / "raw"))
INDEX_PATH = Path(os.getenv("NAV_INDEX_PATH", DATA_DIR / "index" / "sections.jsonl"))
OUTPUT_DIR = Path(os.getenv("NAV_OUTPUT_DIR", ROOT / "data" / "output"))
AUDIT_LOG_PATH = OUTPUT_DIR / "audit_log.jsonl"
SUMMARIES_PATH = DATA_DIR / "summaries.json"
VERSIONS_DIR = DATA_DIR / "versions"       # dated eCFR section snapshots used by "what changed"
DATASETS_DIR = Path(os.getenv("NAV_DATASETS_DIR", DATA_DIR / "datasets"))  # saved public data tables (<id>.csv + <id>.meta.json)
EXAMPLES_PATH = ROOT / "site" / "examples.json" if _OWN else DATA_DIR / "examples.json"
QUESTIONS_PATH = ROOT / "eval" / ("questions.json" if _OWN else f"questions_{REPO['id']}.json")
EVAL_JSON_PATH = ROOT / "eval" / "results.json" if _OWN else DATA_DIR / "eval_results.json"
EVAL_MD_PATH = ROOT / "eval" / "results.md" if _OWN else DATA_DIR / "eval_results.md"
STATIC_PAGE_PATH = ROOT / "docs" / "index.html"

DISCLAIMER = REPO.get("disclaimer") or ("Unofficial demo using public documents. Not legal advice. "
                                        "A qualified person must interpret these documents.")
EXAMPLE_SECTION = str(REPO.get("example_section") or "70.6")
STATIC_DISCLAIMER = ("Demo with pre-generated answers from public documents. Unofficial. "
                     "Not legal advice. A qualified person must interpret these documents.")
NOT_ADDRESSED = "These sources do not address this."

# The topics the indexed documents cover. The out-of-scope reply lists these, and a test checks each one has
# documents in the index, so the message cannot drift from the collection. (label, source id prefix or type)
# They come from the active repository file.
SCOPE_TOPICS = [(t["label"], t["key"]) for t in REPO["scope_topics"]]
LIVE_ENABLED = bool(REPO["live"])
MIN_COVERAGE = float(REPO["retrieval"]["min_coverage"])
