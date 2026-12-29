# E015: reranker x links

## Test set (main result)

110 questions in 106 independent groups. Same nDCG@10 as the saved run: 440 of 440 values.

| Setup | nDCG@10 | MRR@10 | Recall@10 | Recall@16 | A right clause in the 16 |
|---|---|---|---|---|---|
| base | 0.750 | 0.715 | 0.895 | 0.928 | 103 of 110 |
| rerank | 0.799 | 0.777 | 0.900 | 0.930 | 103 of 110 |
| links | 0.732 | 0.690 | 0.895 | 0.928 | 103 of 110 |
| both | 0.769 | 0.735 | 0.900 | 0.930 | 103 of 110 |

nDCG@10:

| Comparison | Change | 95% interval | p | p, Holm | Better / same / worse | Smallest change it could see |
|---|---|---|---|---|---|---|
| reranker, no links | +0.049 | -0.012 to +0.108 | 0.114 | 0.490 | 32 / 62 / 16 | 0.086 |
| reranker, with links | +0.037 | -0.025 to +0.098 | 0.236 | 0.684 | 32 / 60 / 18 | 0.088 |
| links, no reranker | -0.018 | -0.040 to +0.002 | 0.098 | 0.490 | 1 / 101 / 8 | 0.030 |
| links, with reranker | -0.030 | -0.050 to -0.012 | < 0.001 | 0.002 | 0 / 98 / 12 | 0.028 |
| both against base | +0.019 | -0.044 to +0.080 | 0.555 | 0.684 | 30 / 59 / 21 | 0.088 |
| interaction | -0.012 | -0.031 to +0.006 | 0.228 | 0.684 | 3 / 98 / 9 | 0.026 |

Recall@16:

| Comparison | Change | 95% interval | p | p, Holm | Better / same / worse | Smallest change it could see |
|---|---|---|---|---|---|---|
| reranker, no links | +0.003 | -0.024 to +0.029 | 0.756 | 1.000 | 3 / 106 / 1 | 0.036 |
| reranker, with links | +0.003 | -0.024 to +0.029 | 0.756 | 1.000 | 3 / 106 / 1 | 0.036 |
| links, no reranker | +0.000 | +0.000 to +0.000 | 1.000 | 1.000 | 0 / 110 / 0 | 0.000 |
| links, with reranker | +0.000 | +0.000 to +0.000 | 1.000 | 1.000 | 0 / 110 / 0 | 0.000 |
| both against base | +0.003 | -0.024 to +0.029 | 0.756 | 1.000 | 3 / 106 / 1 | 0.036 |
| interaction | +0.000 | +0.000 to +0.000 | 1.000 | 1.000 | 0 / 110 / 0 | 0.000 |

A right clause among the 16 sources:

| Comparison | Gained | Lost | p (McNemar) |
|---|---|---|---|
| reranker, no links | 1 | 1 | 1.000 |
| reranker, with links | 1 | 1 | 1.000 |
| links, no reranker | 0 | 0 | 1.000 |
| links, with reranker | 0 | 0 | 1.000 |
| both against base | 1 | 1 | 1.000 |

## Dev set (was used to choose the setup)

100 questions in 90 independent groups. Same nDCG@10 as the saved run: 400 of 400 values.

| Setup | nDCG@10 | MRR@10 | Recall@10 | Recall@16 | A right clause in the 16 |
|---|---|---|---|---|---|
| base | 0.696 | 0.665 | 0.838 | 0.873 | 90 of 100 |
| rerank | 0.770 | 0.750 | 0.858 | 0.884 | 91 of 100 |
| links | 0.700 | 0.674 | 0.838 | 0.861 | 89 of 100 |
| both | 0.738 | 0.720 | 0.850 | 0.884 | 91 of 100 |

nDCG@10:

| Comparison | Change | 95% interval | p | p, Holm | Better / same / worse | Smallest change it could see |
|---|---|---|---|---|---|---|
| reranker, no links | +0.074 | +0.023 to +0.128 | 0.006 | 0.031 | 32 / 54 / 14 | 0.075 |
| reranker, with links | +0.037 | -0.017 to +0.093 | 0.193 | 0.481 | 29 / 53 / 18 | 0.078 |
| links, no reranker | +0.005 | -0.012 to +0.023 | 0.627 | 0.627 | 3 / 95 / 2 | 0.025 |
| links, with reranker | -0.032 | -0.060 to -0.005 | 0.023 | 0.092 | 2 / 82 / 16 | 0.039 |
| both against base | +0.042 | -0.014 to +0.101 | 0.160 | 0.481 | 31 / 50 / 19 | 0.082 |
| interaction | -0.037 | -0.061 to -0.015 | 0.002 | 0.011 | 3 / 81 / 16 | 0.033 |

Recall@16:

| Comparison | Change | 95% interval | p | p, Holm | Better / same / worse | Smallest change it could see |
|---|---|---|---|---|---|---|
| reranker, no links | +0.012 | -0.026 to +0.051 | 0.597 | 1.000 | 6 / 90 / 4 | 0.056 |
| reranker, with links | +0.024 | -0.008 to +0.061 | 0.238 | 1.000 | 6 / 91 / 3 | 0.050 |
| links, no reranker | -0.012 | -0.035 to +0.000 | 0.503 | 1.000 | 0 / 98 / 2 | 0.028 |
| links, with reranker | +0.000 | +0.000 to +0.000 | 1.000 | 1.000 | 0 / 100 / 0 | 0.000 |
| both against base | +0.012 | -0.026 to +0.051 | 0.597 | 1.000 | 6 / 90 / 4 | 0.056 |
| interaction | +0.012 | +0.000 to +0.035 | 0.503 | 1.000 | 2 / 98 / 0 | 0.028 |

A right clause among the 16 sources:

| Comparison | Gained | Lost | p (McNemar) |
|---|---|---|---|
| reranker, no links | 3 | 2 | 1.000 |
| reranker, with links | 3 | 1 | 0.625 |
| links, no reranker | 0 | 1 | 1.000 |
| links, with reranker | 0 | 0 | 1.000 |
| both against base | 3 | 2 | 1.000 |

## Link questions

DRAFT: 20 labels are not checked by a person. Do not quote.

20 questions in 13 independent groups. Same nDCG@10 as the saved run: 80 of 80 values.

| Setup | nDCG@10 | MRR@10 | Recall@10 | Recall@16 | A right clause in the 16 |
|---|---|---|---|---|---|
| base | 0.505 | 0.703 | 0.546 | 0.571 | 19 of 20 |
| rerank | 0.485 | 0.721 | 0.529 | 0.571 | 19 of 20 |
| links | 0.611 | 0.753 | 0.658 | 0.746 | 19 of 20 |
| both | 0.751 | 0.740 | 0.850 | 0.892 | 19 of 20 |

nDCG@10:

| Comparison | Change | 95% interval | p | p, Holm | Better / same / worse | Smallest change it could see |
|---|---|---|---|---|---|---|
| reranker, no links | -0.020 | -0.116 to +0.050 | 0.666 | 0.666 | 7 / 7 / 6 | 0.117 |
| reranker, with links | +0.141 | -0.040 to +0.252 | 0.156 | 0.313 | 11 / 3 / 6 | 0.211 |
| links, no reranker | +0.106 | +0.067 to +0.156 | 0.008 | 0.046 | 9 / 11 / 0 | 0.063 |
| links, with reranker | +0.267 | +0.145 to +0.347 | 0.011 | 0.054 | 14 / 5 / 1 | 0.146 |
| both against base | +0.247 | +0.068 to +0.359 | 0.040 | 0.161 | 14 / 1 / 5 | 0.210 |
| interaction | +0.161 | +0.030 to +0.245 | 0.058 | 0.175 | 10 / 4 / 6 | 0.155 |

Recall@16:

| Comparison | Change | 95% interval | p | p, Holm | Better / same / worse | Smallest change it could see |
|---|---|---|---|---|---|---|
| reranker, no links | +0.000 | +0.000 to +0.000 | 1.000 | 1.000 | 0 / 20 / 0 | 0.000 |
| reranker, with links | +0.146 | -0.046 to +0.297 | 0.376 | 1.000 | 5 / 14 / 1 | 0.255 |
| links, no reranker | +0.175 | +0.077 to +0.297 | 0.030 | 0.181 | 7 / 13 / 0 | 0.157 |
| links, with reranker | +0.321 | +0.137 to +0.441 | 0.030 | 0.181 | 10 / 10 / 0 | 0.219 |
| both against base | +0.321 | +0.137 to +0.441 | 0.030 | 0.181 | 10 / 10 / 0 | 0.219 |
| interaction | +0.146 | -0.046 to +0.297 | 0.376 | 1.000 | 5 / 14 / 1 | 0.255 |

A right clause among the 16 sources:

| Comparison | Gained | Lost | p (McNemar) |
|---|---|---|---|
| reranker, no links | 0 | 0 | 1.000 |
| reranker, with links | 0 | 0 | 1.000 |
| links, no reranker | 0 | 0 | 1.000 |
| links, with reranker | 0 | 0 | 1.000 |
| both against base | 0 | 0 | 1.000 |

## Test and dev together (exploratory: dev favours the chosen setup)

210 questions in 196 independent groups. nDCG@10:

| Comparison | Change | 95% interval | p | p, Holm | Better / same / worse | Smallest change it could see |
|---|---|---|---|---|---|---|
| reranker, no links | +0.061 | +0.020 to +0.102 | 0.003 | 0.012 | 64 / 116 / 30 | 0.058 |
| reranker, with links | +0.037 | -0.005 to +0.079 | 0.079 | 0.238 | 61 / 113 / 36 | 0.060 |
| links, no reranker | -0.007 | -0.021 to +0.006 | 0.306 | 0.335 | 4 / 196 / 10 | 0.020 |
| links, with reranker | -0.031 | -0.048 to -0.015 | < 0.001 | 0.001 | 2 / 180 / 28 | 0.024 |
| both against base | +0.030 | -0.013 to +0.073 | 0.167 | 0.335 | 61 / 109 / 40 | 0.061 |
| interaction | -0.024 | -0.039 to -0.009 | 0.002 | 0.010 | 6 / 179 / 25 | 0.021 |

## By question type (exploratory), nDCG@10

| Set, type | n | base | rerank | links | both |
|---|---|---|---|---|---|
| retrieval_test_v1, current | 79 | 0.750 | 0.830 | 0.746 | 0.807 |
| retrieval_test_v1, historical | 17 | 0.793 | 0.860 | 0.713 | 0.801 |
| retrieval_test_v1, changed | 14 | 0.698 | 0.554 | 0.671 | 0.519 |
| retrieval_dev_v1, current | 60 | 0.633 | 0.715 | 0.644 | 0.694 |
| retrieval_dev_v1, historical | 20 | 0.774 | 0.823 | 0.764 | 0.743 |
| retrieval_dev_v1, changed | 20 | 0.806 | 0.881 | 0.806 | 0.862 |
| links_dev_v1, current | 16 | 0.492 | 0.437 | 0.590 | 0.692 |
| links_dev_v1, historical | 4 | 0.554 | 0.675 | 0.694 | 0.989 |
