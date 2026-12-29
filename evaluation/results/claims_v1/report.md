Claims: 236, 84 of them wrong. Checked by a person: 0.
Real claims of Gemini: 102, 2 of them wrong. The rest was written for this test.
DRAFT labels: do not quote these numbers until every claim is checked.

| Checker | AUC (95%) | Wrong claims found | Precision | Right claims flagged | Time |
|---|---|---|---|---|---|
| rules only (Phase 3) |  | 0.00 | n/a | 0.0% | 0 ms |
| missing words | 0.57 (0.49 to 0.66) | 0.00 | 0.00 | 4.6% | 0 ms |
| NLI xsmall, quote | 0.63 (0.51 to 0.74) | 0.25 | 0.75 | 4.6% | 372 ms |
| NLI xsmall, quote, contradiction | 0.90 (0.84 to 0.94) | 0.64 | 0.86 | 5.9% | 372 ms |
| NLI xsmall, clause | 0.67 (0.54 to 0.78) | 0.24 | 0.71 | 5.3% | 455 ms |
| NLI xsmall, clause, contradiction | 0.91 (0.87 to 0.95) | 0.64 | 0.87 | 5.3% | 455 ms |
| NLI xsmall, context | 0.88 (0.83 to 0.93) | 0.54 | 0.83 | 5.9% | 705 ms |
| NLI xsmall, context, contradiction | 0.90 (0.87 to 0.94) | 0.62 | 0.88 | 4.6% | 705 ms |
| NLI small, quote | 0.59 (0.48 to 0.69) | 0.07 | 0.46 | 4.6% | 313 ms |
| NLI small, quote, contradiction | 0.81 (0.74 to 0.86) | 0.48 | 0.85 | 4.6% | 313 ms |
| NLI small, clause | 0.60 (0.48 to 0.71) | 0.05 | 0.44 | 3.3% | 428 ms |
| NLI small, clause, contradiction | 0.80 (0.75 to 0.85) | 0.45 | 0.84 | 4.6% | 428 ms |
| NLI small, context | 0.84 (0.78 to 0.89) | 0.37 | 0.78 | 5.9% | 524 ms |
| NLI small, context, contradiction | 0.83 (0.78 to 0.88) | 0.54 | 0.87 | 4.6% | 524 ms |
| NLI base, quote | 0.66 (0.55 to 0.76) | 0.18 | 0.62 | 5.9% | 658 ms |
| NLI base, quote, contradiction | 0.88 (0.83 to 0.94) | 0.71 | 0.87 | 5.9% | 658 ms |
| NLI base, clause | 0.68 (0.57 to 0.78) | 0.24 | 0.69 | 5.9% | 813 ms |
| NLI base, clause, contradiction | 0.90 (0.85 to 0.94) | 0.75 | 0.88 | 5.9% | 813 ms |
| NLI base, context | 0.90 (0.86 to 0.94) | 0.68 | 0.89 | 4.6% | 1126 ms |
| NLI base, context, contradiction | 0.91 (0.87 to 0.95) | 0.75 | 0.88 | 5.9% | 1126 ms |
| in the app: NLI xsmall, clause, contradiction > 0.5 |  | 0.51 | 0.98 | 0.7% |  |
| judge |  | 0.99 | 0.98 | 1.3% |  |
| judge reads what the app doubts |  | 0.51 | 1.00 | 0.0% |  |
| app or judge |  | 0.99 | 0.97 | 2.0% |  |

Judge against the labels: Cohen's kappa 0.97. No clear verdict on 0 claims.

| Wrong claims found, by kind | actor | as given | condition | extra | modality | reversed | scope | value |
|---|---|---|---|---|---|---|---|---|
| rules only (Phase 3) | 0 of 10 | 0 of 2 | 0 of 21 | 0 of 4 | 0 of 15 | 0 of 9 | 0 of 19 | 0 of 4 |
| missing words | 0 of 10 | 0 of 2 | 0 of 21 | 0 of 4 | 0 of 15 | 0 of 9 | 0 of 19 | 0 of 4 |
| NLI xsmall, quote | 0 of 10 | 0 of 2 | 2 of 21 | 1 of 4 | 7 of 15 | 6 of 9 | 5 of 19 | 0 of 4 |
| NLI xsmall, quote, contradiction | 8 of 10 | 0 of 2 | 12 of 21 | 1 of 4 | 11 of 15 | 8 of 9 | 11 of 19 | 3 of 4 |
| NLI xsmall, clause | 0 of 10 | 1 of 2 | 2 of 21 | 0 of 4 | 5 of 15 | 6 of 9 | 6 of 19 | 0 of 4 |
| NLI xsmall, clause, contradiction | 8 of 10 | 0 of 2 | 11 of 21 | 1 of 4 | 11 of 15 | 9 of 9 | 12 of 19 | 2 of 4 |
| NLI xsmall, context | 7 of 10 | 0 of 2 | 6 of 21 | 3 of 4 | 11 of 15 | 7 of 9 | 11 of 19 | 0 of 4 |
| NLI xsmall, context, contradiction | 6 of 10 | 0 of 2 | 12 of 21 | 1 of 4 | 10 of 15 | 9 of 9 | 14 of 19 | 0 of 4 |
| NLI small, quote | 0 of 10 | 0 of 2 | 0 of 21 | 0 of 4 | 4 of 15 | 1 of 9 | 1 of 19 | 0 of 4 |
| NLI small, quote, contradiction | 6 of 10 | 0 of 2 | 8 of 21 | 1 of 4 | 8 of 15 | 7 of 9 | 8 of 19 | 2 of 4 |
| NLI small, clause | 0 of 10 | 0 of 2 | 0 of 21 | 0 of 4 | 4 of 15 | 0 of 9 | 0 of 19 | 0 of 4 |
| NLI small, clause, contradiction | 5 of 10 | 0 of 2 | 5 of 21 | 1 of 4 | 7 of 15 | 9 of 9 | 9 of 19 | 2 of 4 |
| NLI small, context | 4 of 10 | 0 of 2 | 3 of 21 | 2 of 4 | 7 of 15 | 6 of 9 | 9 of 19 | 0 of 4 |
| NLI small, context, contradiction | 6 of 10 | 0 of 2 | 6 of 21 | 1 of 4 | 9 of 15 | 8 of 9 | 13 of 19 | 2 of 4 |
| NLI base, quote | 0 of 10 | 0 of 2 | 1 of 21 | 2 of 4 | 4 of 15 | 3 of 9 | 5 of 19 | 0 of 4 |
| NLI base, quote, contradiction | 8 of 10 | 0 of 2 | 14 of 21 | 1 of 4 | 12 of 15 | 8 of 9 | 14 of 19 | 3 of 4 |
| NLI base, clause | 0 of 10 | 0 of 2 | 0 of 21 | 1 of 4 | 4 of 15 | 7 of 9 | 6 of 19 | 2 of 4 |
| NLI base, clause, contradiction | 8 of 10 | 2 of 2 | 13 of 21 | 1 of 4 | 12 of 15 | 9 of 9 | 15 of 19 | 3 of 4 |
| NLI base, context | 9 of 10 | 1 of 2 | 9 of 21 | 3 of 4 | 11 of 15 | 8 of 9 | 13 of 19 | 3 of 4 |
| NLI base, context, contradiction | 9 of 10 | 0 of 2 | 13 of 21 | 1 of 4 | 11 of 15 | 9 of 9 | 16 of 19 | 4 of 4 |
| in the app: NLI xsmall, clause, contradiction > 0.5 | 6 of 10 | 0 of 2 | 9 of 21 | 1 of 4 | 9 of 15 | 9 of 9 | 9 of 19 | 0 of 4 |
| judge | 10 of 10 | 1 of 2 | 21 of 21 | 4 of 4 | 15 of 15 | 9 of 9 | 19 of 19 | 4 of 4 |
| judge reads what the app doubts | 6 of 10 | 0 of 2 | 9 of 21 | 1 of 4 | 9 of 15 | 9 of 9 | 9 of 19 | 0 of 4 |
| app or judge | 10 of 10 | 1 of 2 | 21 of 21 | 4 of 4 | 15 of 15 | 9 of 9 | 19 of 19 | 4 of 4 |

| Flagged claims that are really wrong, if this share is wrong: | 2% | 10% | 30% |
|---|---|---|---|
| rules only (Phase 3) | 0% | 0% | 0% |
| missing words | 0% | 0% | 0% |
| NLI xsmall, quote | 10% | 38% | 70% |
| NLI xsmall, quote, contradiction | 18% | 55% | 82% |
| NLI xsmall, clause | 8% | 33% | 66% |
| NLI xsmall, clause, contradiction | 20% | 58% | 84% |
| NLI xsmall, context | 16% | 50% | 79% |
| NLI xsmall, context, contradiction | 22% | 60% | 85% |
| NLI small, quote | 3% | 15% | 40% |
| NLI small, quote, contradiction | 17% | 53% | 82% |
| NLI small, clause | 3% | 14% | 38% |
| NLI small, clause, contradiction | 17% | 52% | 81% |
| NLI small, context | 11% | 41% | 73% |
| NLI small, context, contradiction | 19% | 56% | 83% |
| NLI base, quote | 6% | 25% | 56% |
| NLI base, quote, contradiction | 20% | 57% | 84% |
| NLI base, clause | 8% | 31% | 63% |
| NLI base, clause, contradiction | 21% | 58% | 84% |
| NLI base, context | 23% | 62% | 86% |
| NLI base, context, contradiction | 21% | 58% | 84% |
| in the app: NLI xsmall, clause, contradiction > 0.5 | 61% | 90% | 97% |
| judge | 61% | 89% | 97% |
| judge reads what the app doubts | 100% | 100% | 100% |
| app or judge | 51% | 85% | 96% |
