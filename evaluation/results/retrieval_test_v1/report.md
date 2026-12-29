Questions: 110, checked by a person: 110.

| Setup | Recall@10 | MRR@10 | nDCG@10 | Not in force, top 10 | Not in force, 1st |
|---|---|---|---|---|---|
| bm25 | 0.738 | 0.439 | 0.506 | 57.4% | 54.5% |
| dense | 0.758 | 0.408 | 0.486 | 58.6% | 63.6% |
| hybrid | 0.809 | 0.437 | 0.525 | 58.7% | 60.9% |
| bm25 + date | 0.856 | 0.635 | 0.681 | 0.0% | 0.0% |
| dense + date | 0.866 | 0.641 | 0.690 | 0.0% | 0.0% |
| hybrid + date | 0.895 | 0.715 | 0.750 | 0.0% | 0.0% |
| hybrid + date + links | 0.895 | 0.690 | 0.732 | 0.0% | 0.0% |
| hybrid + date + rerank | 0.900 | 0.777 | 0.799 | 0.0% | 0.0% |
| hybrid + date + rerank + links | 0.900 | 0.735 | 0.769 | 0.0% | 0.0% |
| bm25 + date, no context | 0.819 | 0.585 | 0.635 | 0.0% | 0.0% |
| dense + date, no context | 0.762 | 0.549 | 0.595 | 0.0% | 0.0% |
| hybrid + date, no context | 0.853 | 0.628 | 0.673 | 0.0% | 0.0% |

| Comparison | Change in nDCG@10 | 95% interval |
|---|---|---|
| date filter: hybrid → hybrid + date | +0.225 | +0.186 to +0.267 |
| hybrid vs BM25: bm25 + date → hybrid + date | +0.069 | +0.024 to +0.116 |
| hybrid vs dense: dense + date → hybrid + date | +0.060 (not clear) | -0.002 to +0.121 |
| parents' context: hybrid + date, no context → hybrid + date | +0.077 | +0.014 to +0.147 |
| links between clauses: hybrid + date → hybrid + date + links | -0.018 (not clear) | -0.040 to +0.002 |
| reranker: hybrid + date → hybrid + date + rerank | +0.049 (not clear) | -0.008 to +0.104 |
| reranker, with links: hybrid + date + links → hybrid + date + rerank + links | +0.037 (not clear) | -0.022 to +0.094 |

| nDCG@10 by question type | current | historical | changed |
|---|---|---|---|
| bm25 | 0.480 | 0.643 | 0.486 |
| dense | 0.482 | 0.603 | 0.366 |
| hybrid | 0.517 | 0.585 | 0.496 |
| bm25 + date | 0.666 | 0.776 | 0.651 |
| dense + date | 0.713 | 0.719 | 0.523 |
| hybrid + date | 0.750 | 0.793 | 0.698 |
| hybrid + date + links | 0.746 | 0.713 | 0.671 |
| hybrid + date + rerank | 0.830 | 0.860 | 0.554 |
| hybrid + date + rerank + links | 0.807 | 0.801 | 0.519 |
| bm25 + date, no context | 0.625 | 0.692 | 0.622 |
| dense + date, no context | 0.578 | 0.567 | 0.721 |
| hybrid + date, no context | 0.663 | 0.721 | 0.669 |
