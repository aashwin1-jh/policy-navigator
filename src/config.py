"""Central settings: model names, paths, switches. Change models here only."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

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
RAW_DIR = Path(os.getenv("NAV_RAW_DIR", ROOT / "data" / "raw"))
INDEX_PATH = Path(os.getenv("NAV_INDEX_PATH", ROOT / "data" / "index" / "sections.jsonl"))
OUTPUT_DIR = Path(os.getenv("NAV_OUTPUT_DIR", ROOT / "data" / "output"))
AUDIT_LOG_PATH = OUTPUT_DIR / "audit_log.jsonl"
EXAMPLES_PATH = ROOT / "site" / "examples.json"
QUESTIONS_PATH = ROOT / "eval" / "questions.json"
EVAL_JSON_PATH = ROOT / "eval" / "results.json"
EVAL_MD_PATH = ROOT / "eval" / "results.md"
STATIC_PAGE_PATH = ROOT / "docs" / "index.html"

DISCLAIMER = ("Unofficial demo using public documents. Not legal advice. "
              "A qualified person must interpret these documents.")
STATIC_DISCLAIMER = ("Demo with pre-generated answers from public documents. Unofficial. "
                     "Not legal advice. A qualified person must interpret these documents.")
NOT_ADDRESSED = "These sources do not address this."

# The topics the indexed documents cover. The out-of-scope reply lists these, and a test checks each one has
# documents in the index, so the message cannot drift from the collection. (label, source id prefix or type)
SCOPE_TOPICS = [
    ("Interstate quarantine, isolation and detention: 42 CFR Part 70", "ecfr-42-70"),
    ("Foreign quarantine, arriving travelers and imports: 42 CFR Part 71", "ecfr-42-71"),
    ("Confidentiality of substance use disorder patient records: 42 CFR Part 2", "ecfr-42-2"),
    ("HHS funding opportunities posted on Grants.gov", "funding_notice"),
    ("Federal Register notices from the CDC and HRSA", "federal_register"),
]
