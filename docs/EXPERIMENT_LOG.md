# Experiment log

One entry per measured run. Numbers are copied from the run's own output.

## E001: Retrieval baseline (2026-12-25)

- **Question:** do the date filter, parents' context and hybrid search each improve retrieval?
- **Data:** `evaluation/datasets/retrieval_dev_v1.csv`, 100 questions. **Labels are unchecked drafts, so these numbers must not be quoted yet.**
- **Setup:** 1,517 search units with context, 1,222 without; `BAAI/bge-small-en-v1.5`; BM25 k1 = 1.2, b = 0.75; RRF k = 60 over 50 candidates per list.
- **Where:** Prince's laptop, CPU. About 2.5 minutes. Cost $0.
- **Command:** `uv run python -m circulartrail.retrieval.cli eval`
- **Files:** `evaluation/results/retrieval_dev_v1/report.md` and `scores.json` (byte-identical over two runs).

| Comparison (nDCG@10) | From | To | Change | 95% interval |
|---|---|---|---|---|
| Date filter (hybrid) | 0.486 | 0.696 | +0.210 | +0.170 to +0.250 |
| Parents' context (hybrid + date) | 0.605 | 0.696 | +0.091 | +0.040 to +0.143 |
| Hybrid against BM25 (with date) | 0.640 | 0.696 | +0.056 | +0.002 to +0.108 |
| Hybrid against dense (with date) | 0.653 | 0.696 | +0.043 | -0.011 to +0.097 |

- **Results not in force, top 10:** 62.6% without the filter, 0.0% with it.
- **Conclusion:** keep hybrid + date + context. The gain over dense alone is not shown by this question set.
- **Next:** check the labels, then run again. Baseline for query rewriting (Phase 3) and a reranker (Phase 5).
