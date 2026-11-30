# Reference design: deploying the Navigator with an agency's or nonprofit's own documents

Figures marked **MEASURED** come from this repo's audit log or evaluation run. Anything marked **ASSUMPTION** must be confirmed with the partner in discovery.

## 1. Users and workflow

| Who | Does what |
|---|---|
| Policy analyst or grant writer | Asks "what does X say?", asks for a plain-language rewrite, or pulls the eligibility, award, deadline and required documents from a notice. Reads the answer next to the original text. |
| Counsel / compliance officer / program officer | Owns every interpretation. The tool refuses to interpret and points to them. |
| Content owner | Keeps the document collection current (section 4). |
| IT / security owner | Holds the API key, reviews the audit log, controls who can use live mode. |

## 2. Components

See the flowchart in the README. Ingestion and splitting run offline on the agency's own public documents; retrieval is BM25 (no vector database needed); one router call, one answer call with Citations, a code verifier and, only for flagged answers, one Opus call. A read-only MCP connector plus a topic-review skill (`skills/topic-review`) let an analyst use the same documents from Claude Code. A browse-only dashboard shows saved results; a password-gated live mode answers new questions.

## 3. Using your own documents

1. Put public documents in `data/raw/<collection>/` as JSON in the shapes `src/ingest_*.py` write (title, date, url, text or sections) or add an ingester.
2. Run `python -m src.split`, then write 20-30 questions with expected behavior (`eval/build_questions.py` shows the pattern, including refusal and not-found cases).
3. Run the evaluation, review the questions and hand-check the judge **before** anyone relies on it.

## 4. Keeping sources up to date

Documents change (**MEASURED:** the Federal Register feed moved between two ingests an hour apart). Re-ingest on a schedule (**ASSUMPTION:** daily for notices, weekly for regulations), keep the dated snapshot in git, show each answer's source date (the citation label includes it), and re-run the evaluation after any re-ingest. Flag answers whose source is older than an agreed threshold.

## 5. Where humans review

- **Interpretation:** always a qualified person; the tool refuses and says so.
- **Evaluation set:** a domain expert writes or reviews the questions.
- **Judge:** a person confirms at least 10 of the Opus judge's decisions (and a sample monthly).
- **Withheld answers:** answers the verifier rejects twice show only the passages; a reviewer can read why from the problems list.

## 6. Security and access controls

- Least privilege: only the pipeline host holds the API key (secrets manager, never code). Analysts use the app; browse mode needs no key.
- Live mode needs a key **and** a password, is limited per session, and logs every question. **ASSUMPTION:** an agency would replace the shared password with its own single sign-on.
- Audit log of every model call (model requested and served, tokens, question, passage ids). **CHECK:** questions may contain sensitive context, so set a retention rule and consider redacting.
- Documents and questions are treated as data (prompt-injection hygiene). Only public documents are indexed. **CHECK:** data residency and the model provider's retention terms against agency policy.
- Rotate the key quarterly and immediately on any suspected leak. Keep a low spending cap in the Console.

## 7. Monitoring

| Signal | Source | Watch for |
|---|---|---|
| Faithfulness and refusal rates | Re-run the evaluation monthly and after any re-ingest | A drop against the baseline in `eval/results.md` |
| Retrieval hit rate | Same run | A fall after new documents are added |
| False refusals ("not addressed" or withheld for answerable questions) | Audit log, user reports | Rising rate: improve splitting, synonyms or add embeddings |
| Verifier hard failures | Pipeline output | Frequent modal-word failures: review the prompt |
| Fallback use | Audit log `fallback_used` | Results no longer attributable to one model |
| Cost | Audit log tokens | Retry loops or unusually long documents |

## 8. Cost

**Method:** tokens per call × price per model × questions per week, from the audit log.

**MEASURED (125 questions, including the evaluation runs):**

| Step | Model | Avg tokens in / out | Avg cost per call |
|---|---|---|---|
| Route | Haiku 5.5 | 989 / 62 | about $0.0001 |
| Answer (0.89 calls per question; some questions never reach it) | Sonnet 5.5 | 4,331 / 798 | $0.017 |
| Verifier Level 2 (0.08 calls per question) | Opus 5.5 | 1,306 / 157 | $0.008 |
| Evaluation judge (evaluation only) | Opus 5.5 | 2,055 / 151 | $0.011 |

**Added features (MEASURED on a small sample):** a document summary costs about **$0.013** (4 summaries averaging 2,837 tokens in and 762 out), so summarizing all 130 documents once is about **$1.70-$2**, paid once and saved. A chat follow-up rewrite costs about **$0.0001** on top of the normal question cost. Find costs nothing: it uses no model.

**About $0.016 per question** in production (no judge), **about $0.023** per evaluation question. Example: 200 questions a week is about **$3.20 a week**, or about $170 a year (**ASSUMPTION:** that volume). The whole 30-question evaluation costs roughly $0.70. Model spend is small next to the cost of the expert time needed to write and review the evaluation questions.

## 9. Rollout in three phases

| Phase | What happens | Exit criteria (**ASSUMPTION**: agree with the partner) |
|---|---|---|
| 1. Pilot (4 weeks) | Analysts use it alongside their normal process on one collection; every unhelpful or wrong answer is logged | Reviewed evaluation set; faithfulness and refusal rates meet the agreed bar; judge confirmed by hand |
| 2. Assisted (8 weeks) | Analysts start from the cited answers; track time saved and corrections | Measurable time saved; no unverified statement relied on |
| 3. Routine | Scheduled re-ingest, monthly evaluation, quarterly review of the question set and refusal behavior | Monitoring per section 7 |

## 10. Questions for discovery

1. Which documents do people search today, and how long does it take?
2. Which questions must always go to counsel or a compliance officer?
3. Who owns the document collection and how often does it change?
4. What are your rules on cloud services, data residency and AI vendors?
5. Who will write and review the evaluation questions, and who confirms the judge?
6. What would make you stop trusting it? (That sets the thresholds.)
7. Do users need accounts, single sign-on or access logs?

## 11. Known limits

Keyword search can miss paraphrases; the code verifier does not detect dropped modal words; outputs vary between runs; summary mode reads Grants.gov synopsis fields, not full NOFO PDFs; and it is not legal advice.
