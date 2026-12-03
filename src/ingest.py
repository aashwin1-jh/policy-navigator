"""One command to download a whole repository and build its index, driven by its YAML file.

    python -m src.ingest                      # the active repository (NAV_REPO, default hhs_public_health)
    python -m src.ingest --repo hhs_medicaid  # another one
    python -m src.ingest --repo usda_nutrition --skip funding

Needs internet (eCFR, Federal Register and Grants.gov public APIs; no keys). Spends no API credit.
"""
import argparse
import os
import sys


def main() -> None:
    parser = argparse.ArgumentParser(description="Download and index one repository")
    parser.add_argument("--repo", help="repository id (a file name in repositories/, without .yaml)")
    parser.add_argument("--skip", nargs="*", default=[], choices=["ecfr", "fr", "funding"], help="sources to leave out")
    args = parser.parse_args()
    if args.repo:
        os.environ["NAV_REPO"] = args.repo  # must be set before src.config is imported
    from src import config, ingest_ecfr, ingest_fr, ingest_funding, split
    repo = config.REPO
    print(f"Repository: {repo['id']} ({repo['name']})\nFiles go to: {config.DATA_DIR}\n")
    problems = []
    steps = [
        ("ecfr", lambda: ingest_ecfr.fetch(ingest_ecfr.DEFAULT_PARTS)),
        ("fr", lambda: ingest_fr.fetch(ingest_fr.DEFAULT_LIMIT, ingest_fr.DEFAULT_AGENCIES, ingest_fr.DEFAULT_TYPES, ingest_fr.DEFAULT_SINCE)),
    ]
    if repo.get("grants"):   # funding notices are optional: a repository without a grants block has none
        steps.append(("funding", lambda: ingest_funding.fetch_grants_gov(int(repo["grants"]["count"]))))
    for name, run in steps:
        if name in args.skip:
            continue
        print(f"--- {name} ---")
        try:
            run()
        except SystemExit as err:      # ingest_fr reports an incomplete download this way
            problems.append(f"{name}: {err}")
        except Exception as err:       # network or parse error: keep going, report at the end
            problems.append(f"{name}: {type(err).__name__}: {err}")
    sections = split.build_index()
    meta = split.build_meta()
    print(f"\nIndexed {len(sections)} sections from {len(meta)} documents.")
    if problems:
        sys.exit("INCOMPLETE. These sources had problems:\n  " + "\n  ".join(problems))
    print("Done. Next: NAV_REPO=%s streamlit run app.py" % repo["id"])


if __name__ == "__main__":
    main()
