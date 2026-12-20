# Budget tracker

Hard cap: **$10 USD cumulative** for all external services. No paid call without Prince's explicit approval.

## Summary

| | USD |
| --- | --- |
| Confirmed spend to date | 0.00 |
| Remaining | 10.00 |
| Planned allocation (Phases 5 to 8) | 5.00 |
| Untouched contingency | 5.00 |

## Spend log

| Date | Item | Provider | Tokens / units | Cost (USD) | Approved by |
| --- | --- | --- | --- | --- | --- |
| (none yet) | | | | | |

## Projected spend (estimates at Gemini 3.5 Flash-Lite paid prices, $0.30 in / $2.50 out per 1M tokens, checked 2026-12-19)

| Item | Assumption | Estimate |
| --- | --- | --- |
| Relationship extraction | ~150 calls x 3k in / 0.5k out | 0.33 |
| Synthetic training questions | ~2,000 clauses x 1.5k in / 0.3k out | 2.40 (aim for $0 on free tier) |
| Final generation runs | 4 configs x 150 questions x 6k in / 0.6k out | 2.00 |
| LLM judge meta-evaluation | 600 judgments x 3k in / 0.3k out | 1.00 |
| Demo usage | a few hundred queries | 0.50 |
| Hosting | local Docker + tunnel | 0.00 |
| **Worst case** | | **~6.25** |

## Free tiers relied on (verify before each use)

- Gemini API free tier: limits visible only in AI Studio; content may be used to improve Google products.
- Kaggle notebooks: ~30 GPU-hours/week (user-reported, not documented by Kaggle).
- Google Colab: no published quota.
- GitHub Actions: free for public repositories.

## Cost-saving decisions

- All databases, embeddings, rerankers and NLI run locally (ADR-001, ADR-004).
- Paid LLM calls disabled in config by default; per-run dollar cap = 0.
- Unit and integration tests use mocked LLM responses.
- Embeddings are cached by content hash; unchanged clauses are never re-embedded.
