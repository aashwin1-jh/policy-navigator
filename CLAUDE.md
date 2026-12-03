# CLAUDE.md (policy-navigator)

## Project
Policy & Funding Navigator: finds and restates what public health documents SAY. It never interprets.

## Rules
- Public documents only. No internal or company material.
- The answering model may use ONLY the passages passed to it. No outside knowledge.
- Every statement must carry a citation to a passage. Drop statements without one.
- Preserve modal words (must, shall, may, should), numbers, dates and defined terms exactly.
- Never answer 'does this apply to me / am I compliant / should I'. Show the passages and say a qualified person must decide.
- Keep model names in src/config.py. Never put API keys in code.
- Propose a short plan before editing files; run tests after each change.
- The public Streamlit app runs in browse mode (pre-generated examples). Live mode needs a key AND a password.
- Never write eval/questions.json expectations to match the tool's output; the author reviews them first.

## API notes (Claude 5.5 models)
- No `temperature`, `top_p` or `top_k`: non-default values are rejected. No `thinking` setting either.
- Structured output: `messages.parse(output_format=<pydantic model>)`. Citations (document blocks) cannot be combined with structured output, so the answer step returns text parsed in code.
- All model calls go through `src/llm.py`, which audit-logs each one.

## Commands
- Tests: pytest
- Ingest: python -m src.ingest_fr / src.ingest_ecfr / src.ingest_funding --grants-gov 20
- Build index: python -m src.split
- Ask: python -m src.app "your question"
- Evaluate: python -m eval.run_eval
- Dashboard: streamlit run app.py
- Another repository: python -m src.ingest --repo <id>, then NAV_REPO=<id> for any command (files in repositories/)
- Status metadata only: python -m src.split --meta-only
- What changed: python -m src.compare <section> <from YYYY-MM-DD> [to]
- Digest: python -m src.digest
- Data tables: python -m src.ingest_data --repo <id> (or --from-file <csv>)
- Data evaluation (free, no model): NAV_REPO=<id> python -m eval.run_data_eval

## Repositories
- The active repository is repositories/<NAV_REPO>.yaml (default hhs_public_health). Never hard-code an agency, CFR title or topic in src/.
- data/index/sections.jsonl of the default repository is the frozen evaluation snapshot: do not rebuild it casually.
- Data modules are code only and never interpret.
- Compare, status, pinpoint and digest are code only: they must never import the API library or call a model.
