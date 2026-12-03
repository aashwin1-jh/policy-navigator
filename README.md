# Policy & Funding Navigator

Ask a question about public health regulations or HHS funding notices and get back **what the documents say**, with a citation for every statement and the original text beside it. It never tells you what the documents *mean for you*.

> Unofficial demo using public documents. Not legal advice. A qualified person must interpret these documents.

**Live demo: https://policy-navigator-medi.streamlit.app/** runs the Medicaid and CHIP repository (`app_medicaid.py`): Find, Data (state enrollment reported to CMS), Compare, Digest and About work for anyone, free and with no AI. It has no Chat (switched off with `chat: false` in its repository file). If a key and password are set, a password-gated Summarize button also appears; it has not been evaluated on the Medicaid documents. The public health repository described first below (quarantine rules, CDC and HRSA notices, HHS funding notices) runs locally with `streamlit run app.py` and is not part of the live demo.

## Why it exists

Public health policy lives in long, dense documents: Federal Register notices, regulations in the CFR, and funding announcements. People need to find and understand what a document says, fast. But legal or compliance interpretation by an AI is exactly what a careful public-sector customer will not accept. So the restraint is the feature: *"Does this apply to my clinic?"* gets a refusal that still shows the relevant passages and says a qualified person must decide.

## What you can do

| | What it does | Needs the API? |
|---|---|---|
| **Find** | Keyword search over every document (eCFR sections, Federal Register notices, funding notices). Type a topic or a section number like `70.6`; filter by collection and type; read the full text in place | No: free |
| **Summarize** | A button on every document: a short cited summary of what it says (3 to 6 statements; funding notices give eligibility, award, deadline and required documents), checked by the same verifier. Saved summaries show instantly | Only to create a new one |
| **Chat** | A conversation with follow-ups ("and what about members of the military?"), optionally limited to one document. Every answer is cited; interpretive questions are refused; anything outside the covered topics gets a fixed "outside what I can do" note that lists them | Yes: key + password, 5 requests per session |
| **Examples** | Real pre-generated answers, including refusals and a not-found | No |

## The three-layer "no interpretation" design

| Layer | What it does |
|---|---|
| 1. Only the retrieved text | The answering model sees only the top passages found by search, never its memory of the law |
| 2. Cite everything | Claude's Citations feature attaches the exact source text to each statement; statements with no citation are dropped |
| 3. Check, then refuse | A verifier checks numbers, dates, dollar amounts and the modal words (must, shall, may, should, required) against the cited text. A router sends interpretive and out-of-scope questions to a safe fallback |

## How it works

```mermaid
flowchart TD
  subgraph BUILD["Built once"]
    A["Federal Register + eCFR Title 42 + Grants.gov HHS notices<br/>(public documents)"] -->|raw text| B["Split into labeled sections<br/>~300 words, code"]
    B -->|sections.jsonl| C["BM25 keyword index<br/>code"]
  end
  subgraph RUN["Runs for every question"]
    Q["Question"] --> R{"Agent 0: Router<br/>Claude Haiku 5.5"}
    R -->|interpretive| X["Refusal + top passages<br/>safe fallback"]
    R -->|out of scope| Y["Scope note<br/>safe fallback"]
    R -->|lookup / plain language / summary| S["Retriever: top 5 passages<br/>code"]
    S -->|no match| N["'These sources do not address this'"]
    S -->|passages only| AN["Agent 1: Answer with Citations<br/>Claude Sonnet 5.5"]
    AN -->|cited statements| V{"Agent 2: Verifier<br/>code checks, then Opus 5.5 if flagged"}
    V -->|pass| OUT["Answer + citations + original text"]
    V -->|fail: retry once| AN
    V -->|fails twice| N
  end
  C -.-> S
  OUT --> L["Audit log of every model call"]

  classDef data fill:#dbeafe,stroke:#2563eb,color:#111
  classDef code fill:#e5e7eb,stroke:#6b7280,color:#111
  classDef claude fill:#dcfce7,stroke:#16a34a,color:#111
  classDef guard fill:#ede9fe,stroke:#7c3aed,color:#111
  classDef safe fill:#ffedd5,stroke:#ea580c,color:#111
  class A,Q,OUT,L data
  class B,C,S code
  class R,AN claude
  class V guard
  class X,Y,N safe
```

Colors: blue = data, gray = code, green = Claude agent, purple = safeguard, orange = safe fallback.

| Agent | Job | Model |
|---|---|---|
| 0. Router | Classify: lookup, plain_language, summary, interpretive, out_of_scope | `claude-haiku-5-5` |
| 1. Answer | Write from the retrieved passages only, with citations. Summary mode returns `field: value` lines parsed in code (Citations cannot be combined with structured output) | `claude-sonnet-5-5` |
| 2. Verifier | Code checks first; Opus judges only flagged answers. A failed answer is retried once with the reasons, then withheld | code, then `claude-opus-5-5` |

Hard failures are **never** rescued by the judge: a modal word not in the cited text (`may` turned into `must`, or `shall` into `must`), advice or applicability language ("you should", "your clinic"), or a statement with no citation.

## Data

All public, no keys needed: the **Federal Register API** (the committed snapshot holds **18** notices: 16 from the CDC and 2 from HRSA, because an earlier ingest stopped early and went unnoticed; the evaluation ran on exactly this snapshot. `src.ingest_fr` now verifies and prints its per-agency counts and exits with an error if anything failed, and a complete run fetches up to 48 across the CDC, HRSA and SAMHSA. The guide's "Public Health Service" agency page mostly holds 2004-2022 documents, so `--agencies public-health-service` is available but not the default), the **eCFR API** (42 CFR Parts 2, 70 and 71, with section numbers kept) and the **Grants.gov API** (20 HHS funding opportunities: eligibility, award amounts, dates, description). PDFs you download by hand into `data/raw/funding/` are also supported (`--pdfs`).

`data/index/sections.jsonl` (422 sections) is committed as the frozen snapshot the evaluation ran against: the Federal Register and Grants.gov change daily, so a fresh ingest gives a different corpus.

## Run it

Requires Python 3.10+.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # paste your key into .env (never commit it)
```

```bash
python -m src.ingest_fr --limit 48          # Federal Register
python -m src.ingest_ecfr                   # eCFR Title 42, Parts 2, 70, 71
python -m src.ingest_funding --grants-gov 20
python -m src.split                         # builds data/index/sections.jsonl
python -m src.app "What does 42 CFR 70.6 say about detaining people with quarantinable diseases?"
python -m src.summarize --all --dry-run     # how many documents still need a saved summary (spends nothing)
python -m src.summarize --all               # create them (about $0.013 each; resumable, skips fresh ones)
pytest                                      # 210 offline tests, no API calls
RUN_LIVE=1 pytest -k live                   # the router accuracy test (spends a few cents)
streamlit run app.py                        # the app (browse mode)
```

## Switch the repository (another agency, same code)

The documents the tool covers are defined by one YAML file in `repositories/`. No code names an agency, a CFR title or a topic: ingest, the out-of-scope note and the router's topic list all read the active file.

| Repository | Covers | State |
|---|---|---|
| `hhs_public_health` (default) | 42 CFR Parts 2, 70, 71; CDC and HRSA notices; 20 HHS funding notices | Ingested; the evaluation ran on it |
| `hhs_medicaid` | 42 CFR Parts 430, 431, 435, 438, 440, 457; CMS rules and notices; 10 HHS funding notices | **Not ingested yet** |
| `usda_nutrition` | 7 CFR Parts 271 to 273 (SNAP); Food and Nutrition Service documents; 10 USDA funding notices | **Not ingested yet** |

```bash
python -m src.ingest --repo hhs_medicaid          # downloads and indexes it (public APIs, no key, no API credit)
NAV_REPO=hhs_medicaid streamlit run app.py        # the same app on that repository
NAV_REPO=hhs_medicaid python -m src.summarize --all --dry-run   # summaries are per repository; this only counts them
```

A new repository keeps its files under `data/repos/<id>/`. To add one, copy a YAML file and edit it. The agency names in the two new files have **not been checked against the live Federal Register API** (the build machine had no access to it); the ingest stops with an error naming the agency if one returns nothing. The evaluation questions are specific to the default repository, so a new repository has no measured results until questions are written for it (`eval/questions_<id>.json`).

## Status labels, paragraph citations, what changed, digest

- **Status on every citation.** Each source line carries a label made by code from the publisher's metadata: *In force (eCFR, up to date as of ...)*, *Final rule*, *Interim final rule*, *PROPOSED rule: not in force*, *Notice*, or for funding notices whether the listed due date has passed. When a snapshot lacks the metadata the label says so. Build the metadata with `python -m src.split --meta-only` (it does not touch `sections.jsonl`).
- **Paragraph-level citations.** eCFR citations read `42 CFR 70.6(a)(1)`, located by code (`src/pinpoint.py`). On the saved evaluation answers 78 of 86 eCFR citations resolve to a paragraph; the rest stay at section level because the quoted words span paragraphs or the section has no designators. It never guesses.
- **What changed** (`src/compare.py`, the Compare page, or a chat question such as "What changed in 42 CFR 70.6 since 2024-01-01?"). Two dated eCFR versions of a section are diffed paragraph by paragraph **by code, with no model call**, and both texts are shown with dates and links. It needs internet the first time; fetched versions are saved. **Not yet run against the live eCFR**: the tests use a stand-in for the API.
- **Digest** (`python -m src.digest` or the Digest page): a PowerPoint deck and a PDF built from saved files only (no model call). Newest Federal Register documents with their saved, verified summaries and source text; charts of award ceilings and due dates; saved what-changed comparisons. Every slide and page carries the as-of date and the disclaimer. Previews: `docs/digest_preview_deck.png`, `docs/digest_preview_pdf.png`.
- **Retrieval floor** (`retrieval.min_coverage` in the repository file, off by default): when the best passage contains less than that share of the question's words, the tool answers "These sources do not address this" without calling the answer model. It is off because it has not been tuned against the evaluation set.
- **Evaluation additions.** Two code-checked metrics are now reported: citation coverage and quote fidelity. Recomputed offline from the saved run (`eval/responses.json`): 121 of 126 answered statements carry a citation (the other 5 are "not stated in these sources" lines in funding summaries) and 134 of 134 cited quotes appear word for word in their passage. `eval/extra_cases.json` holds 9 **unreviewed draft** boundary cases (injection, pressure, not in the repository, eligibility bait); run them with `python -m eval.run_eval --extra` after reviewing them. They have not been run.

## Evaluation

30 questions with the expected behavior decided in advance: 10 lookups (4 paraphrased with no section number), 6 plain-language rewrites, 6 funding summaries, 5 interpretive (must refuse) and 3 unanswerable. Funding expectations are copied by code from Grants.gov's structured fields, not written by a model.

**Latest run (a draft: the questions have not been reviewed by the author yet, and the Opus judge has not been checked by hand):**

| Metric | Result |
|---|---|
| Retrieval hit rate (expected source in the top 5) | 90.9% (20/22) |
| Faithfulness (answered questions judged faithful and containing the expected values) | 100% (20/20) |
| Correct refusals (interpretive refused, unanswerable declined) | 100% (8/8) |
| False refusals (answerable but not answered) | 9.1% (2/22) |

**Read these numbers carefully:**
- It is **one run**. Without a fixed temperature (not allowed on these models) results vary: across four runs on the same questions, faithfulness was 100%, 89.5%, 94.7% and 100% (the first on an easier set, before four lookups were paraphrased).
- Three failures remain: two paraphrased questions where keyword search misses the right section (L04, L07), and L09, whose expectation is questionable (section 71.11 never defines a "bill of health", so "These sources do not address this" may be correct).
- The judge's decisions need a person: `eval/judge_review.csv` has one row per judged answer. Fill `human_verdict` (pass/fail) for at least 10, then re-run `python -m eval.run_eval`.

```bash
python -m eval.build_questions    # rebuild the draft question set (provenance in the file's header)
# read eval/questions.json; fix anything wrong; set "reviewed": true
python -m eval.run_eval           # about $0.02 per question; writes eval/results.md, results.json, responses.json
python -m src.build_site          # rebuilds site/examples.json and docs/index.html from the same run
```

## Demo

- **Static page:** `docs/index.html` (one file, no external libraries, readable on mobile) with 10 pre-generated examples. Enable GitHub Pages from the `/docs` folder.
- **Streamlit app (`app.py`):** pages **Find**, **Compare**, **Digest**, **Examples**, **Evaluation** and **About**, plus **Chat** when live features are configured and **Data** for a repository with a data table. The app lists only what works where it runs: a page with nothing to show is left out, the Summarize button appears only on documents with a saved summary (or with live features), and "Ask about this" only with live features. The Digest page shows charts; the PowerPoint and PDF are made from the command line (`python -m src.digest`), not downloaded from the app. The *public* parts (Find, saved summaries, Examples) read saved files only: no API key, no cost, and they import no API library (a test checks that in a fresh process). The *live* parts (Chat, and summaries for documents without a saved one) are off unless an API key **and** `APP_PASSWORD` are configured; they then need the password, allow 5 model requests per session (a chat question or a new summary each counts as one), and audit-log every request. For local live features, create `.streamlit/secrets.toml` (git-ignored; **never commit it**):

```toml
ANTHROPIC_API_KEY = "your-key-here"
APP_PASSWORD = "pick-a-long-random-phrase"
```

Saved summaries live in `data/summaries.json` and carry a hash of the document text they were written from, so after a re-ingest a summary whose text changed is treated as stale and never shown as current. Right now the file covers all 130 documents: **124 verified summaries and 6 withheld** (the verifier rejected them twice because the summary changed a modal word, e.g. `may` or `shall`, so they show the source text only). Of the verified ones, 13 ran longer than the 3 to 6 statement target and carry a warning, and 3 cover only the first sections of a very long document. A re-run (`python -m src.summarize --all`) skips anything saved and current, withheld ones included; retry those with `--force --only <id>`.

**Deployment.** The live demo is deployed on Streamlit Community Cloud from branch `main` with main file `app_medicaid.py` and Python 3.11. If its Secrets hold an API key and `APP_PASSWORD`, Summarize is offered behind the password (the Medicaid app never offers Chat); leave Secrets empty for a browse-only deployment with no AI and no cost. Keep a low monthly spending cap in the Anthropic Console whenever a key is set.

## Connector (MCP) and topic-review skill

`src/mcp_server.py` is a **read-only** connector over the same saved index: `list_topics`, `search_documents`, `get_document` and `get_saved_summary`. It makes no model call, needs no API key, writes nothing and adds the disclaimer to every answer. `skills/topic-review/SKILL.md` is a Claude skill that uses it to write a short, cited review of what the documents say about a topic, under the same rules as the app: quote exactly, keep modal words, drop what cannot be checked, refuse interpretation, and reply "outside what I can do" (with the topic list) to anything else.

```bash
pip install -r requirements.txt
claude mcp add public-health-navigator -- "$(pwd)/.venv/bin/python" "$(pwd)/src/mcp_server.py"
cp -r skills/topic-review ~/.claude/skills/        # then ask: "Use topic-review: what do these documents say about quarantine?"
```

The connector is unit-tested and starts correctly over stdio (initialize and tool listing checked); I have **not yet run the skill end to end** in Claude Code, so the two commands above are untested. **Claude Science** supports custom skills and connectors, but its docs do not confirm that it can load an MCP server, so I have not claimed it works there and have not tried it. The skill is a prompt, not code: its checks are only as reliable as the model following them, so unlike the app it has no code verifier and has not been evaluated.

## Data page (Medicaid and CHIP enrollment, `hhs_medicaid` repository only)

A repository can list a public data table under `datasets:` in its YAML file. The `hhs_medicaid` repository lists one:

- **Dataset:** [State Medicaid and CHIP Applications, Eligibility Determinations, and Enrollment Data](https://data.medicaid.gov/dataset/6165f45b-ca93-5bb5-9d06-db29c692a360), Centers for Medicare & Medicaid Services, updated monthly.
- **Saved release:** `pi-dataset-november-2026-release.csv`, retrieved 2026-12-02 (publisher's last update 2026-11-30): 11,322 rows, 51 states including DC, months 2013-09 to 2026-08. The ingest checked the row count against the publisher's API (11,322 both).
- **What the page does:** pick one of six measures, up to four states and a month range. It shows a line chart, the table with every cell as published, and statements built from fixed templates, each with its citation (dataset, filter, retrieval date, link). No model is used, so it needs no key and costs nothing.
- **Caveats shown as labels:** each state reports a month twice, first a *preliminary* count and later an *updated* one, and both rows are in the file. The page says which one each number is, and by default uses the updated report where one exists. Publisher's footnotes (for example "Includes Retroactive Enrollments") are shown. A blank cell is shown as "not reported" and is never drawn as zero or filled in.
- **What it refuses:** it reports what states reported. It does not say why a number changed, what will happen next, or what anyone should do; the "Ask about this data" box answers by code and gives a fixed refusal to those questions. A regulation can be shown beside the chart only when you pick the section, with the line "The tool does not say whether one affected the other." Differences between two months are labelled "calculated by this tool", never presented as published figures.

```bash
python -m src.ingest --repo hhs_medicaid          # the regulation text and CMS notices (free; needed for "show a regulation beside this")
python -m src.ingest_data --repo hhs_medicaid     # the data file (or: --from-file <csv you downloaded>)
streamlit run app_medicaid.py                     # the same app on the hhs_medicaid repository (this is the file the live demo runs)
NAV_REPO=hhs_medicaid python -m eval.run_data_eval
```

**Data evaluation (draft, unreviewed):** 12 cases in `eval/data_cases_hhs_medicaid.json`, with expected values copied by code from cells of the saved file. Latest run: numeric fidelity 100% (8 cases), refusal accuracy 100% (4 cases). This is a weak check by design: the tool reads the same file, so it shows that no number is altered on the way to the page, not that the file is right.

**Not built or not verified:**
- The column names come from the CSV header. The publisher's data dictionary and API spell some of them differently (`preliminary_updated` vs `Preliminary or Updated`), so a future release that renames a column stops the ingest with the difference.
- The file has no explicit "suppressed" marker in these six measures (only blanks). A non-numeric cell would be shown as published, but that path is tested only on a made-up fixture.
- Community engagement (work requirement) metrics are not in this dataset and were not found on data.medicaid.gov on 2026-12-02, so they are not included.
- This repository has no funding notices (its `grants` block was removed; funding is optional per repository). Many of its 30 CMS notices are about Medicare, because the feed covers all of CMS.
- The chart's four colours pass the palette validator (lightness, chroma, colour-blind separation). It warns that the green and yellow have low contrast against the page, which is why each line has a direct label and the page has a table.
- Chat does not know about the data. No router or chat change was made.

## Limitations

- **Keyword search can miss paraphrases** and long documents can crowd the top results (the 12,000-word dog-import section is 45 chunks). Embeddings or query expansion would help; the hit rate above shows how often it matters.
- **The code verifier catches added or changed modal words, not dropped ones** (`as may be necessary` became `as is necessary` in one earlier run; the Opus judge caught it, the code did not).
- **Summary mode** reads a notice's synopsis fields from Grants.gov, not the full NOFO PDF.
- **Summaries and follow-up rewriting are not part of the 30-question evaluation.** Summaries pass the same code checks (citations, numbers, modal words, advice language) and I read the first few by hand, but there is no measured faithfulness rate for them yet. The chat's follow-up rewriter once added a section number from the model's own memory (it was right, and the "Searched for:" line shows it, but the prompt now forbids it).
- Very long documents (the 12,000-word dog-import section) are summarized from their first sections and labeled partial.
- Documents change; the index is a snapshot. Dates and amounts are only as current as the snapshot.
- The corpus is a small sample (3 CFR parts with 92 sections, 18 Federal Register notices, 20 funding notices).
- Not legal advice. A qualified person must interpret these documents.

## Documents

- [docs/GOVERNANCE.md](docs/GOVERNANCE.md): governance note (draft; `[CHECK]` items need the author)
- [docs/REFERENCE_DESIGN.md](docs/REFERENCE_DESIGN.md): how a state agency or nonprofit could deploy it with its own documents, with measured cost

## AI assistance

The code was written with Claude Code. The author directs the design, reviews the questions and the judge, and owns the evaluation.
