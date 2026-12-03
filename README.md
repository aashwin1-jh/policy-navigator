# Medicaid & CHIP Policy Navigator

Shows what public Medicaid and CHIP documents say and what states reported to CMS.

**Open it:** https://policy-navigator-medi.streamlit.app/

> Not an official CMS or HHS product. Not legal advice. A qualified person must interpret these documents.

## What it does

| Page | What you can do |
|---|---|
| **Find** | Search the documents by words or section number (for example `435.916`) and read each one's full text, with its source link |
| **Data** | Pick a measure, up to four states and a range of months; see a chart, a table with every value as published, and statements that name their source. Optionally show a regulation section you choose beside the chart |
| **Compare** | See how the text of one section of 42 CFR differs between two dates |
| **Digest** | Charts of the documents held and the reported figures for Virginia, Maryland, the District of Columbia and Nebraska |
| **About** | Sources, snapshot dates and limits |

## What it does not do

It does not answer questions, interpret rules, give advice, predict, or say why a figure changed. It does not use AI. The box on the Data page only points to the page's controls or says why it cannot answer.

## Sources

| Source | What is held |
|---|---|
| eCFR | 657 sections from 42 CFR Parts 430, 431, 435, 438, 440 and 457, as of 2026-12-01 |
| Federal Register | 30 documents from the Centers for Medicare & Medicaid Services, published 2026-11-02 to 2026-11-27 |
| data.medicaid.gov | [State Medicaid and CHIP Applications, Eligibility Determinations, and Enrollment Data](https://data.medicaid.gov/dataset/6165f45b-ca93-5bb5-9d06-db29c692a360): 11,322 rows, months 2013-09 to 2026-08, retrieved 2026-12-02 (publisher's last update 2026-11-30). The row count was checked against the publisher's API |

Only public, aggregate data is used. There is no patient-level, client or company data.

## Reading the figures

- States report each month twice: a **preliminary** count, then an **updated** one. Every figure says which it is. By default the updated one is shown where it exists.
- Publisher's footnotes are shown. A blank cell is shown as **not reported**, never as zero.
- Differences between two months are **calculated by this tool**, not published figures.

## Limits

- **Snapshot:** nothing updates automatically. Check the linked source before relying on a date, rule or figure.
- **Search:** it matches words. It can miss documents that use different terms, and its results are not a complete list of the rules that apply.
- **Federal Register coverage:** only 8 of the 30 documents name Medicaid or CHIP in their title. The source covers all of CMS, so some are about Medicare or are general information-collection notices.
- **No funding notices.**
- **Compare** needs a connection to ecfr.gov for dates not already downloaded. Section 435.916 for 2025-12-03 and 2026-12-01 is saved.
- **Checking:** the automated tests and the data check show that figures are not altered between the saved file and the page, not that the publisher's file is correct. The 12 data test cases are a draft that has not been reviewed by a person.
- **Hosting:** the app runs on Streamlit Community Cloud, which puts idle apps to sleep; the first visit can take a minute.

## Run and maintain it

Requires Python 3.10+.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
streamlit run app_medicaid.py
```

To refresh the snapshot (public APIs, no key, no cost), then run the checks:

```bash
python -m src.ingest --repo hhs_medicaid
python -m src.ingest_data --repo hhs_medicaid
pytest
NAV_REPO=hhs_medicaid python -m eval.run_data_eval
```

After a refresh, update the dates and counts in this README, commit the changed data, and merge to `main`; the app redeploys on its own. The About page reads its figures from the saved files.

**Settings** are in `repositories/hhs_medicaid.yaml` (documents, dataset, measures, digest states). Deployment uses branch `main`, main file `app_medicaid.py`, Python 3.11 and no Secrets.

## Other documentation

The same code also runs a separate public health repository that has AI features. It is not part of this product: see [docs/PUBLIC_HEALTH.md](docs/PUBLIC_HEALTH.md), whose [governance note](docs/GOVERNANCE.md) and [reference design](docs/REFERENCE_DESIGN.md) apply to it.

Built with Claude Code.
