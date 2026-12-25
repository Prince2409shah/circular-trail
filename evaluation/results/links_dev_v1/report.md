Questions: 20, checked by a person: 0.
DRAFT labels: do not quote these numbers until every question is checked.

| Setup | Recall@10 | MRR@10 | nDCG@10 | Not in force, top 10 | Not in force, 1st |
|---|---|---|---|---|---|
| bm25 | 0.379 | 0.408 | 0.309 | 63.5% | 60.0% |
| dense | 0.346 | 0.372 | 0.279 | 63.0% | 55.0% |
| hybrid | 0.408 | 0.456 | 0.344 | 62.5% | 55.0% |
| bm25 + date | 0.475 | 0.642 | 0.447 | 0.0% | 0.0% |
| dense + date | 0.487 | 0.580 | 0.427 | 0.0% | 0.0% |
| hybrid + date | 0.546 | 0.703 | 0.505 | 0.0% | 0.0% |
| hybrid + date + links | 0.658 | 0.753 | 0.611 | 0.0% | 0.0% |
| hybrid + date + rerank | 0.529 | 0.721 | 0.485 | 0.0% | 0.0% |
| hybrid + date + rerank + links | 0.850 | 0.740 | 0.751 | 0.0% | 0.0% |
| bm25 + date, no context | 0.550 | 0.602 | 0.460 | 0.0% | 0.0% |
| dense + date, no context | 0.550 | 0.472 | 0.406 | 0.0% | 0.0% |
| hybrid + date, no context | 0.542 | 0.673 | 0.507 | 0.0% | 0.0% |

| Comparison | Change in nDCG@10 | 95% interval |
|---|---|---|
| date filter: hybrid → hybrid + date | +0.160 | +0.086 to +0.244 |
| hybrid vs BM25: bm25 + date → hybrid + date | +0.058 (not clear) | -0.017 to +0.137 |
| hybrid vs dense: dense + date → hybrid + date | +0.077 | +0.010 to +0.149 |
| parents' context: hybrid + date, no context → hybrid + date | -0.003 (not clear) | -0.088 to +0.080 |
| links between clauses: hybrid + date → hybrid + date + links | +0.106 | +0.052 to +0.162 |
| reranker: hybrid + date → hybrid + date + rerank | -0.020 (not clear) | -0.106 to +0.054 |
| reranker, with links: hybrid + date + links → hybrid + date + rerank + links | +0.141 (not clear) | -0.028 to +0.311 |

| nDCG@10 by question type | current | historical | changed |
|---|---|---|---|
| bm25 | 0.283 | 0.414 | - |
| dense | 0.267 | 0.331 | - |
| hybrid | 0.309 | 0.486 | - |
| bm25 + date | 0.424 | 0.538 | - |
| dense + date | 0.423 | 0.443 | - |
| hybrid + date | 0.492 | 0.554 | - |
| hybrid + date + links | 0.590 | 0.694 | - |
| hybrid + date + rerank | 0.437 | 0.675 | - |
| hybrid + date + rerank + links | 0.692 | 0.989 | - |
| bm25 + date, no context | 0.457 | 0.469 | - |
| dense + date, no context | 0.443 | 0.257 | - |
| hybrid + date, no context | 0.492 | 0.567 | - |
