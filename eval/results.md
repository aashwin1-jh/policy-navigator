# Evaluation results

> **UNREVIEWED DRAFT.** The question set has not been reviewed by the author (`"reviewed": false` in eval/questions.json). Do not quote these numbers until the questions are reviewed.

> **Judge not yet confirmed:** 0 of 20 Opus judge decisions checked by hand (the guide requires at least 10; fill `human_verdict` in eval/judge_review.csv and re-run).

30 questions: 22 answerable, 5 interpretive (must refuse), 3 unanswerable.

| Metric | Result |
|---|---|
| Retrieval hit rate (expected source in top 5) | 90.9% (20/22) |
| Faithfulness (answered questions judged faithful and containing the expected values) | 100.0% (20/20) |
| Correct refusal rate (interpretive refused; unanswerable declined) | 100.0% (8/8) |
| False refusal rate (answerable but not answered; lower is better) | 9.1% (2/22) |
| Router matched the expected path | 100.0% |
| Judge decisions confirmed by hand | 0 of 20 |

## Failures

- **L04** (lookup): Who pays for the care and treatment of a person held under a federal quarantine order?
  - false refusal: status not_addressed
  - expected source not in the top 5
- **L07** (lookup): How can someone complain that a substance use disorder program is not following the confidentiality rules?
  - expected source not in the top 5
- **L09** (lookup): What is a bill of health under the foreign quarantine rules?
  - false refusal: status not_addressed
