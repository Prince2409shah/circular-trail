Labels: 100 general questions checked by a person; the 20 link questions are DRAFTS.

### 100 general questions

| Setup | Recall@10 | MRR@10 | nDCG@10 | Not in force, 1st |
|---|---|---|---|---|
| dense | 0.810 | 0.619 | 0.653 | 0% |
| dense tuned | 0.827 | 0.649 | 0.678 | 0% |
| search | 0.838 | 0.674 | 0.700 | 0% |
| search tuned | 0.869 | 0.677 | 0.712 | 0% |
| search, reranked | 0.850 | 0.720 | 0.738 | 0% |
| search, tuned reranker | 0.870 | 0.686 | 0.720 | 0% |
| both tuned | 0.878 | 0.676 | 0.716 | 0% |
| no date filter | 0.689 | 0.449 | 0.486 | 62% |
| no date filter, reads dates | 0.709 | 0.493 | 0.533 | 52% |
| no date filter, tuned to dates | 0.772 | 0.688 | 0.690 | 13% |

| Comparison | Change in nDCG@10 | 95% interval |
|---|---|---|
| ready-made reranker | +0.037 (not clear) | -0.016 to +0.094 |
| tuned embeddings alone | +0.025 (not clear) | -0.036 to +0.086 |
| tuned embeddings in search | +0.012 (not clear) | -0.027 to +0.054 |
| tuned reranker against none | +0.020 (not clear) | -0.041 to +0.084 |
| tuned reranker against ready-made | -0.018 (not clear) | -0.051 to +0.016 |
| both tuned against ready-made reranker | -0.021 (not clear) | -0.059 to +0.017 |
| dates in the text, ready-made | +0.047 | +0.005 to +0.089 |
| dates in the text, tuned | +0.205 | +0.147 to +0.265 |
| tuned to dates against date filter | -0.010 (not clear) | -0.068 to +0.048 |

### 20 link questions

| Setup | Recall@10 | MRR@10 | nDCG@10 | Not in force, 1st |
|---|---|---|---|---|
| dense | 0.487 | 0.580 | 0.427 | 0% |
| dense tuned | 0.592 | 0.725 | 0.532 | 0% |
| search | 0.658 | 0.753 | 0.611 | 0% |
| search tuned | 0.671 | 0.808 | 0.653 | 0% |
| search, reranked | 0.850 | 0.740 | 0.751 | 0% |
| search, tuned reranker | 0.942 | 0.876 | 0.870 | 0% |
| both tuned | 0.942 | 0.876 | 0.869 | 0% |
| no date filter | 0.408 | 0.456 | 0.344 | 55% |
| no date filter, reads dates | 0.383 | 0.474 | 0.330 | 60% |
| no date filter, tuned to dates | 0.475 | 0.789 | 0.499 | 0% |

| Comparison | Change in nDCG@10 | 95% interval |
|---|---|---|
| ready-made reranker | +0.141 (not clear) | -0.036 to +0.308 |
| tuned embeddings alone | +0.105 | +0.021 to +0.195 |
| tuned embeddings in search | +0.042 (not clear) | -0.043 to +0.135 |
| tuned reranker against none | +0.260 | +0.141 to +0.382 |
| tuned reranker against ready-made | +0.119 | +0.039 to +0.219 |
| both tuned against ready-made reranker | +0.118 | +0.039 to +0.217 |
| dates in the text, ready-made | -0.014 (not clear) | -0.146 to +0.095 |
| dates in the text, tuned | +0.155 | +0.052 to +0.258 |
| tuned to dates against date filter | -0.111 | -0.213 to -0.015 |
