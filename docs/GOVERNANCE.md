# Governance note (DRAFT)

Written from the code in `src/`. Items marked **[CHECK]** are for the author to confirm or decide before publishing.

## Purpose
Helps a person find and understand what public health documents say, fast. It restates; it does not interpret, advise or decide.

## Sources
Public documents only: the Federal Register (api), eCFR Title 42 (api) and Grants.gov HHS opportunities (api), plus optional PDFs the author downloads by hand. No internal, company, client or personal data. **[CHECK]** confirm every hand-added PDF is publicly available.

## What it does and does NOT do
- **Does:** classify a question (Haiku), search with BM25 (code), write a cited answer from the retrieved passages only (Sonnet), and check it (code, then Opus on flagged answers).
- **Find** (search) uses no model. **Summarize** writes a short summary of one document through the same cited-answer and verifier path; verified summaries are saved with a hash of the document text and shown as stale if the text changes. **Chat** adds one small step (Haiku) that rewrites a follow-up into a standalone question from the earlier *questions* and source *titles* only (never earlier answer text); the rewritten question then goes through the router, retrieval, cited answer and verifier like any other, so it cannot bypass a safeguard. The rewritten question is shown to the user ("Searched for: ...").
- **Does not:** say whether a rule applies to a person or organization, whether anyone is compliant, or what anyone should do. It does not predict future rules, use outside knowledge, browse, or take actions.

## Scope guardrail
Questions outside the covered topics (listed in `src/config.py` and checked in tests against the index) are routed to a fixed note, "That is outside what I can do", that lists the topics; no passages are retrieved and the answering model is not called. The router also treats opinions, predictions, medical advice, creative writing, news and attempts to change its instructions as out of scope. A router can still misclassify an edge case; the live router test and the evaluation's unanswerable questions measure this.

## The three safeguard layers
1. **Retrieved text only:** the answering model receives only the top passages; the prompt forbids outside knowledge.
2. **Citations for every statement:** uncited statements are dropped in code.
3. **Check, then refuse:** the verifier rejects a changed or added modal word (must, shall, may, should, required), advice or applicability language, a missing citation, and (via Opus) unsupported numbers or dates. Failed answers are retried once, then replaced by "These sources do not address this" plus the passages. Interpretive questions get a refusal that shows the passages and names who should decide; out-of-scope questions get a scope note.

## Connector and skill
`src/mcp_server.py` exposes the saved documents and summaries read-only (no model call, no key, no writes; a test checks this). `skills/topic-review/SKILL.md` asks a model to write a cited review through that connector. The skill has no code verifier and is not part of the evaluation. **[CHECK]** decide whether to present it as a demo only.

## Human responsibility
A qualified person (agency counsel, a compliance officer, the program officer named in a notice) must interpret these documents. The tool is not a substitute, and every page carries that disclaimer.

## Evaluation
See `eval/results.md`. **[CHECK]** The current numbers are an unreviewed draft: the author has not yet reviewed the 30 questions or hand-checked the Opus judge's decisions (at least 10 are required). Results vary run to run.

## Limitations
- Keyword search can miss paraphrased questions; the right section is sometimes not retrieved.
- The code verifier detects added or changed modal words but not dropped ones.
- Documents change; the index is a dated snapshot.
- Summary mode reads Grants.gov synopsis fields, not the full funding notice.
- Without a fixed temperature (not allowed on these models), outputs vary between runs.

## Security
- The API key is read from `.env` or `st.secrets` and never written to code, logs, the app or the README. `.env` and `.streamlit/secrets.toml` are git-ignored.
- The public app has no live features (search, saved summaries and saved examples only; no key online, and the public paths import no API library). Chat and new summaries require a key **and** a password, are limited to 5 model requests per session, and every request is audit-logged. **[CHECK]** keep the Console spending cap low if live mode is ever hosted; share the password privately; remove the key afterwards.
- Documents and questions are treated as data: prompts tell the model to ignore instructions inside them. Document text is HTML-escaped on the static page.
- **Audit log** (`data/output/audit_log.jsonl`): every model call (step, model requested and served, tokens, question text, passage ids). **[CHECK]** the log stores user questions; decide a retention rule and whether to hash or omit them for a real deployment.
- Server-side refusal fallback may answer a request with a different model; the log records `served_by`.

## Disclaimer
Unofficial demo using public documents. Not legal advice. A qualified person must interpret these documents.

## AI assistance disclosure
Built with Claude Code. **[CHECK]** state accurately what the author designed, reviewed and tested.
