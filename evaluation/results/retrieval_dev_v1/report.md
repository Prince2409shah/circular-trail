Questions: 100, checked by a person: 0.
DRAFT labels: do not quote these numbers until every question is checked.

| Setup | Recall@10 | MRR@10 | nDCG@10 | Not in force, top 10 | Not in force, 1st |
|---|---|---|---|---|---|
| bm25 | 0.636 | 0.382 | 0.431 | 60.1% | 63.0% |
| dense | 0.631 | 0.351 | 0.401 | 62.6% | 67.0% |
| hybrid | 0.689 | 0.449 | 0.486 | 62.6% | 62.0% |
| bm25 + date | 0.788 | 0.598 | 0.640 | 0.0% | 0.0% |
| dense + date | 0.810 | 0.619 | 0.653 | 0.0% | 0.0% |
| hybrid + date | 0.838 | 0.665 | 0.696 | 0.0% | 0.0% |
| hybrid + date + links | 0.838 | 0.674 | 0.700 | 0.0% | 0.0% |
| hybrid + date + rerank | 0.858 | 0.750 | 0.770 | 0.0% | 0.0% |
| hybrid + date + rerank + links | 0.850 | 0.720 | 0.738 | 0.0% | 0.0% |
| bm25 + date, no context | 0.718 | 0.555 | 0.559 | 0.0% | 0.0% |
| dense + date, no context | 0.721 | 0.566 | 0.556 | 0.0% | 0.0% |
| hybrid + date, no context | 0.764 | 0.602 | 0.605 | 0.0% | 0.0% |

| Comparison | Change in nDCG@10 | 95% interval |
|---|---|---|
| date filter: hybrid → hybrid + date | +0.210 | +0.170 to +0.250 |
| hybrid vs BM25: bm25 + date → hybrid + date | +0.056 | +0.002 to +0.108 |
| hybrid vs dense: dense + date → hybrid + date | +0.043 (not clear) | -0.011 to +0.097 |
| parents' context: hybrid + date, no context → hybrid + date | +0.091 | +0.040 to +0.143 |
| links between clauses: hybrid + date → hybrid + date + links | +0.005 (not clear) | -0.013 to +0.023 |
| reranker: hybrid + date → hybrid + date + rerank | +0.074 | +0.027 to +0.126 |
| reranker, with links: hybrid + date + links → hybrid + date + rerank + links | +0.037 (not clear) | -0.014 to +0.092 |

| nDCG@10 by question type | current | historical | changed |
|---|---|---|---|
| bm25 | 0.340 | 0.574 | 0.559 |
| dense | 0.354 | 0.493 | 0.453 |
| hybrid | 0.393 | 0.636 | 0.613 |
| bm25 + date | 0.546 | 0.727 | 0.832 |
| dense + date | 0.647 | 0.642 | 0.681 |
| hybrid + date | 0.633 | 0.774 | 0.806 |
| hybrid + date + links | 0.644 | 0.764 | 0.806 |
| hybrid + date + rerank | 0.715 | 0.823 | 0.881 |
| hybrid + date + rerank + links | 0.694 | 0.743 | 0.862 |
| bm25 + date, no context | 0.488 | 0.498 | 0.831 |
| dense + date, no context | 0.501 | 0.519 | 0.757 |
| hybrid + date, no context | 0.535 | 0.562 | 0.857 |
