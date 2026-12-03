"""Which public document repository the tool runs on. One YAML file per repository in repositories/.

Switch with the NAV_REPO environment variable (or `--repo` on the ingest command):
    NAV_REPO=usda_nutrition streamlit run app.py
Nothing else in the code names an agency, a CFR title or a topic: ingest, the scope note and the
router's topic list are all read from the active file.
"""
import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
REPO_DIR = ROOT / "repositories"
DEFAULT_REPO = "hhs_public_health"
REQUIRED = ("name", "ecfr", "federal_register", "scope_topics", "router")   # "grants" (funding notices) is optional


class RepositoryError(ValueError):
    """The repository file is missing or incomplete."""


def available() -> list:
    return sorted(p.stem for p in REPO_DIR.glob("*.yaml"))


def load(repo_id: str) -> dict:
    """Read and check one repository file. Raises RepositoryError with a plain message."""
    path = REPO_DIR / f"{repo_id}.yaml"
    if not path.exists():
        raise RepositoryError(f"No repository named {repo_id!r}. Available: {', '.join(available()) or 'none'}")
    repo = yaml.safe_load(path.read_text()) or {}
    missing = [k for k in REQUIRED if k not in repo]
    if missing:
        raise RepositoryError(f"{path.name} is missing: {', '.join(missing)}")
    for key in ("documents", "topics", "examples"):
        if key not in repo["router"]:
            raise RepositoryError(f"{path.name}: router.{key} is missing")
    if not isinstance(repo["ecfr"].get("title"), int) or not repo["ecfr"].get("parts"):
        raise RepositoryError(f"{path.name}: ecfr needs a title number and at least one part")
    repo.setdefault("datasets", [])   # optional: public data tables for the Data page
    for ds in repo["datasets"]:
        need = ("id", "title", "publisher", "source", "identifier", "landing_page", "state_field", "period_field",
                "status_field", "footnote_suffix", "measures")
        lacking = [k for k in need if k not in ds]
        if lacking:
            raise RepositoryError(f"{path.name}: dataset {ds.get('id', '?')!r} is missing: {', '.join(lacking)}")
    repo["id"] = repo_id
    repo.setdefault("default_paths", False)
    repo.setdefault("live", True)     # false: no AI features at all (no password box, Chat or live Summarize), even with a key
    repo.setdefault("retrieval", {}).setdefault("min_coverage", 0.0)
    return repo


def active_id() -> str:
    return os.getenv("NAV_REPO", DEFAULT_REPO)


def load_active() -> dict:
    return load(active_id())


def data_dir(repo: dict) -> Path:
    """Where a repository's raw files, index and summaries live. The original corpus keeps its old paths."""
    return ROOT / "data" if repo["default_paths"] else ROOT / "data" / "repos" / repo["id"]
