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

## E002: First answers with Gemini (2026-12-25)

- **Question:** how good are the cited answers, do more sources help, and what does the date filter add?
- **Data:** `answer_dev_v1.csv`: 100 answerable questions and 25 that must be refused. **Labels are unchecked drafts, so these numbers must not be quoted yet.** The second setup was chosen after reading the mistakes of the first on the same questions.
- **Setup:** `gemini-3.5-flash-lite`; hybrid search with context; at most two attempts.
- **Where:** Prince's laptop, 25 Dec. Recorded cost $0 (free tier).
- **Command:** `uv run python -m circulartrail.answering.cli eval`, and the same with `--setup no-date`
- **Files:** `evaluation/results/answer_dev_v1/full` and `no-date`. The 8-source run is in the git history of `full` (first commit).

| Measure | 8 sources | 16 sources + list rule | 16 sources, no dates |
|---|---|---|---|
| Correct answers | 70% | **80%** | 68% |
| Answers with an outdated fact | 0% | **0%** | 4% |
| Answers citing a clause not in force | 0% | **0%** | 65.6% |
| Citation precision | 91.2% | 92.3% | 50.2% |
| Citation recall | 73.4% | 78.7% | 47.7% |
| A right clause was among the sources | 86% | 94% | 79% |
| Refusal precision | 72.7% | 88.9% | 71.9% |
| Refusal recall | 96% | 96% | 92% |
| Key facts found | 76.8% | 84.3% | 74.7% |
| Claims removed by the checks | 1 | 3 | 2 |
| LLM calls per question | 2.72 | 2.61 | 2.67 |
| Tokens per question, in / out | 2596 / 236 | 4424 / 240 | 5060 / 269 |
| Price per question at paid prices | $0.00137 | $0.00193 | $0.00219 |
| LLM time, median / 95th percentile | 6.2 / 42.9 s | 6.0 / 43.5 s | 6.3 / 40.2 s |

- **8 to 16 sources:** 12 questions became right, 2 became wrong (D001, D088).
- **Date filter:** without the date filter, 68 answers are right instead of 80, 4 contain an outdated fact and 65.6% cite a clause that was not in force. For "What share makes someone a controlling owner?" in 2024, ordinary RAG gives both 10% and 25%. Read the 65.6% with care: many of those citations are 2016 clauses with almost the same words as the 2025 ones, so the fact can still be right. The filter is not better everywhere: 5 questions were right only without it (D001, D034, D043, D087, D088). Part of the gap may come from labels written in the words of the 2025 text (D035).
- **Conclusion:** keep 16 sources and the date filter.
- **Next:** check the labels and score again; measure `no-terms`.
