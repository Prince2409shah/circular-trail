# Experiment log

One entry per measured run. Numbers are copied from the run's own output.

## E001: Retrieval baseline (2026-12-25)

- **Question:** do the date filter, parents' context and hybrid search each improve retrieval?
- **Data:** `evaluation/datasets/retrieval_dev_v1.csv`, 100 questions. The labels were drafts when this ran. Prince checked all 100 on 26 December and changed none, so the numbers stay the same. They are dev scores: name them as such.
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
- **First look at checked labels (26 December):** Prince checked D001 to D040 first and changed none (the other 60 followed the same day). These numbers are read from the saved per-question scores in `scores.json`; nothing was run again. All 40 ask about today's rules, so they say nothing about historical questions.

| 40 checked questions | Right clause in top 10 | nDCG@10 | First result not in force |
|---|---|---|---|
| hybrid, no date filter | 26 of 40 | 0.358 | 77.5% |
| hybrid + date | 34 of 40 | 0.616 | 0.0% |
| hybrid + date + reranker + links (in the app) | 33 of 40 | 0.676 | 0.0% |

- Date filter on these 40: nDCG@10 +0.258 (95% interval +0.197 to +0.317). "Right clause" means at least one of the labelled clauses.
- **Caution:** the assistant wrote the questions and labels, and for most rows Prince saw its suggested answer before deciding. That is weaker than an independent check.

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
- **Later (27 December):** the answer key was checked and changed. With it, these same answers score 72, 82 and 70 instead of 70, 80 and 68. See "Checked answer key" under E012.

## E003: Following links between clauses in search (2026-12-25)

- **Question:** does adding the clauses that good hits point to improve search?
- **Data:** `retrieval_dev_v1.csv` (100 questions) and `links_dev_v1.csv` (20 questions). **All labels are drafts.** The 20 were written from the links themselves, so they show what links can do, not how often they matter.
- **Where:** Prince's laptop, CPU. Cost $0. The settings (3 hits, weight 1) were chosen on these questions with a smaller embedding model in the cloud workspace.
- **Command:** `uv run python -m circulartrail.retrieval.cli eval`

| Question set | Setup | Recall@10 | MRR@10 | nDCG@10 |
|---|---|---|---|---|
| 100 general questions | hybrid + date | 0.838 | 0.665 | 0.696 |
| 100 general questions | hybrid + date + links | 0.838 | 0.674 | 0.700 |
| 20 questions written from links | hybrid + date | 0.546 | 0.703 | 0.505 |
| 20 questions written from links | hybrid + date + links | 0.658 | 0.753 | 0.611 |

| Question set | Change in nDCG@10 | 95% interval |
|---|---|---|
| 100 general questions | +0.005 (not clear) | -0.013 to +0.023 |
| 20 questions written from links | +0.106 | +0.052 to +0.162 |

(The change is computed before rounding, so it can differ from the table by 0.001.)

- **Tried and dropped:** children of linked clauses, clause families, backward links, 5 or 10 starting hits. In the cloud workspace these were equal or worse on the 100 questions.
- **Conclusion:** keep it on. It costs no extra text, does not hurt general questions, and helps linked ones.

## E004: PostgreSQL against Neo4j (2026-12-25)

- **Question:** does a graph database follow our links better?
- **Setup:** Neo4j Community 2026.11 (1 GB heap) and PostgreSQL in the same cloud workspace, same data, one client, one query at a time. Not run on the laptop.
- **Command:** see the top of `experiments/graph_store/compare_stores.py`

| Question | Inputs | Equal answers | PostgreSQL median / p95 | Neo4j median / p95 |
|---|---|---|---|---|
| Amendment chain of a document | 2 | 2 | 1.6 / 3.1 ms | 13.7 / 37.6 ms |
| History of a clause, older direction included | 1190 | 1190 | 1.0 / 1.6 ms | 2.6 / 4.4 ms |
| Clauses within 3 references, on a day | 3570 | 3570 | 1.0 / 1.2 ms | 1.5 / 2.2 ms |

- **Read with care:** the first row has two inputs, repeated three times. Neo4j gets faster as it warms up. With a few hundred links, both are fast enough.
- **Conclusion:** ADR-017, PostgreSQL stays.

## E005: What kind of question is it? (2026-12-25)

- **Data:** `intent_dev_v1.csv`, 189 questions written by the assistant. **Labels are drafts.**
- **Method:** 5-fold cross-validation; all questions of one topic stay in one fold.
- **Command:** `uv run python -m circulartrail.classify.cli eval-intent --llm`

| Method | Macro F1 | F1 rule | F1 compare | F1 history | F1 other | Median time |
|---|---|---|---|---|---|---|
| always "rule" | 0.120 | 0.48 | 0.00 | 0.00 | 0.00 | 0.0 ms |
| keyword rules | 0.589 | 0.65 | 0.85 | 0.85 | 0.00 | 0.0 ms |
| TF-IDF + logistic regression | 0.788 | 0.75 | 0.85 | 0.93 | 0.62 | 7.8 ms |
| gemini-3.5-flash-lite | 0.984 | 0.98 | 0.98 | 0.99 | 0.99 | 1365.0 ms |

| Share of right answers, compared with TF-IDF | Difference | 95% interval |
|---|---|---|
| keyword rules | -0.132 | -0.212 to -0.058 |
| gemini-3.5-flash-lite | +0.196 | +0.138 to +0.254 |

- **Cost:** 189 new model calls, 20,080 tokens in and 2,004 out; $0 recorded (free tier). The median time of the small model varied between runs on the laptop (7.8 and 24.8 ms).

- **Conclusion:** the classifier beats the keyword rule because it can recognise "other"; for "compare" both are equal. **The language model is clearly better than both**, at about 1.4 seconds and one call per question. We keep the small classifier for now, for the reasons in ADR-019.
- **Read with care:** a language model wrote these questions, so they may be unusually easy for a language model.
- **Next:** let the model call that already produces the search terms name the kind too, and measure it. That would add no extra call for normal questions.

## E006: Can the search results tell that there is no answer? (2026-12-25)

- **Data:** the 125 questions of `answer_dev_v1.csv` (25 unanswerable). **Labels are drafts.**
- **Method:** logistic regression on five signals, 5-fold cross-validation repeated 20 times.
- **Command:** `uv run python -m circulartrail.classify.cli eval-answerable`

| Signal | ROC AUC | Unanswerable caught when no answerable question is lost |
|---|---|---|
| all signals, logistic regression | 0.854 | 3 of 25 |
| meaning | 0.779 | 7 of 25 |
| meaning_drop | 0.767 | 2 of 25 |
| words | 0.838 | 5 of 25 |
| overlap | 0.703 | 2 of 25 |
| agreement | 0.833 | 0 of 25 |

The Brier score of the logistic regression is 0.104 (always saying 80%: 0.160; lower is better). The last column picks its limit on these same questions, so it is a best case.

- **Conclusion:** not used. The language model with the quote check refused 24 of 25 (E002).
- **Later (27 December):** U006 was removed from the question set as ambiguous. This experiment was not scored again without it.

## E007: Answers with links (2026-12-25)

- **Question:** do the answers improve now that search follows links?
- **Data and setup:** as E002 with 16 sources, plus links. **Labels are drafts.**
- **Command:** `uv run python -m circulartrail.answering.cli eval` (the setup `no-links` repeats E002)
- **Cost:** 30 new replies, 113,269 tokens in and 5,060 out; $0 recorded (free tier).

| Measure | Without links (E002) | With links |
|---|---|---|
| Correct answers | 80% | 80% |
| Key facts found | 84.3% | 84.7% |
| Citation precision | 92.3% | 92.3% |
| Citation recall | 78.7% | 78.8% |
| A right clause was among the sources | 94% | 94% |
| Refusal precision / recall | 88.9% / 96% | 88.9% / 96% |
| Tokens per question, in / out | 4424 / 240 | 4473 / 244 |

- No question went from right to wrong or from wrong to right.
- **Conclusion:** no gain and no harm on general questions, which fits E003. Links stay on for the questions that need them.
- **Not measured:** answers to the 20 link questions.
- **Later (27 December):** with the checked answer key, both columns score 82 instead of 80. See "Checked answer key" under E012.

## E008: A ready-made reranker (2026-12-25)

- **Question:** does a cross-encoder improve the order of the best 20 hits, and how should it work with links?
- **Data:** `retrieval_dev_v1.csv` (100 questions, checked by Prince on 26 December after this run, none changed) and `links_dev_v1.csv` (20, **still drafts**).
- **Where:** Prince's laptop, CPU. Cost $0.
- **Command:** `uv run python -m circulartrail.retrieval.cli eval`

| nDCG@10 | 100 general questions | 20 link questions |
|---|---|---|
| Date filter only | 0.696 | 0.505 |
| + links (before Phase 5) | 0.700 | 0.611 |
| + reranker, no links | 0.770 | 0.485 |
| **+ reranker, then links (now in the app)** | **0.738** | **0.751** |

| Comparison | General | Links |
|---|---|---|
| Reranker, without links | +0.074 (+0.027 to +0.126) | -0.020 (-0.106 to +0.054), not clear |
| Reranker, with links | +0.037 (-0.014 to +0.092), not clear | +0.141 (-0.028 to +0.311), not clear |

- **Speed:** median 772 ms and maximum 1,165 ms per question (10 questions, 20 clauses each).

- **How the combination was chosen:** in the cloud workspace, with the same models, on the same questions. nDCG@10 (general / link questions):

| Variant | General | Links |
|---|---|---|
| Links, no reranker | 0.700 | 0.611 |
| Reranker, no links | 0.770 | 0.485 |
| Links, then reranker | 0.770 | 0.518 |
| **Reranker, then links from its best 3, two lists fused** | **0.738** | **0.751** |
| The same, with the old order as a third list | 0.749 | 0.536 |
| The same, with the reranked list counted twice | 0.760 | 0.528 |

On all 120 questions, the chosen variant gains +0.055 over links without a reranker (95% interval +0.001 to +0.108).

- **Correction:** the choice was first made with clauses cut at 256 tokens, which gave 0.756 for the chosen variant on general questions. The app reads 512 tokens and gets 0.738 (C5.4). The table shows 512. The chosen variant is still the best on all 120 questions together.

- **Conclusion:** the reranker stays on. Alone it clearly helps on general questions. Together with links the gain is not clear on either set alone. Read the gain with care: it is the best of several variants on these questions.
- **Not measured here:** the effect on Gemini's answers. See E012: no more right answers.

## E009: Which checker finds unsupported claims? (2026-12-25)

- **Question:** can a small local model find claims that their clause does not support?
- **Data:** `claims_dev_v1.csv`: 236 claims, 84 wrong, 39 topics. 102 are real claims of Gemini (2 wrong), 134 were written for this test. **All labels are drafts.**
- **Where:** Prince's laptop, CPU, 33 minutes. Cost $0.
- **Command:** `uv run python -m circulartrail.verify.cli eval`. Full table: `evaluation/results/claims_v1/report.md`.
- **Limit:** at most 5% false alarms on the training topics, tested on other topics (5 folds).

| Checker | AUC (95%) | Wrong claims found | Right claims flagged | Time per claim |
|---|---|---|---|---|
| Rules of Phase 3 | | 0% | 0% | |
| Missing words | 0.57 (0.48 to 0.66) | 0% | 4.6% | |
| xsmall, clause, not proven | 0.67 (0.55 to 0.79) | 24% | 5.3% | 455 ms |
| xsmall, clause, contradiction | 0.91 (0.87 to 0.95) | 64% | 5.3% | 455 ms |
| small, clause, contradiction | 0.80 (0.75 to 0.85) | 45% | 4.6% | 428 ms |
| base, clause, contradiction | 0.90 (0.85 to 0.94) | 75% | 5.9% | 813 ms |
| **In the app: xsmall, clause, contradiction, limit 0.5** | | **51%** | **0.7%** | |

- **Base against xsmall:** the 95% interval of the difference in found claims is -4 to +25 points. Not clear.
- **Real claims only:** the setup in the app flagged 1 of 100 right claims and 0 of 2 wrong ones.
- **If 2% of real claims are wrong:** 61% of the app's warnings would be right, against 20% with the 5% limit.
- **Conclusion:** use the smallest model with the strict limit, as a warning (ADR-023, ADR-024). The limit 0.5 was chosen on these same claims.
- **Measured later:** Gemini as judge (E011) and the effect on whole answers (E012).

## E010: Can the reranker's best score show that the rules have no answer? (2026-12-26)

- **Question:** can we refuse before Gemini is asked, when no clause scores well? (roadmap: "abstention v2")
- **Data:** `answer_dev_v1.csv`, 100 answerable and 25 unanswerable questions, **draft labels**.
- **Where:** cloud container, PyTorch copies of the app's two models, no Gemini. Cost $0.
- **Method:** the reranker reads the 20 best clauses in force. Signal: its best score.

| Limit chosen so that this many answerable questions are lost | Unanswerable questions caught (of 25) |
|---|---|
| 0 | 5 |
| 2 | 10 |
| 5 | 13 |
| 10 | 15 |

- **ROC AUC:** 0.84 (95% interval 0.74 to 0.93), no better than the five signals of Phase 4 (0.85, E006).
- **Why it fails:** "What fee can we charge a customer for a KYC update?" scores higher than many answerable questions. Clauses about KYC updates exist, but none names a fee. The score measures the topic, not the answer.
- **Doubtful label:** U006 ("What limits apply to small accounts opened by an NBFC?") has the highest score of all. "Small account" is a term for banks, so it is labelled unanswerable. But paragraph 28 sets limits for simplified NBFC accounts, and a reader may mean those. The label needs a person's decision.
- **Limits:** the limit was chosen on the same questions, so the table is a best case.
- **Conclusion:** not used. Gemini with the quote check refused 24 of 25 (E002). Instead, a refusal now offers the three closest clauses, so a wrong refusal costs the reader less.
- **Measured later:** the refusals with the reranker (E012): again 24 of 25, and 4 instead of 3 wrong refusals.
- **Later (27 December):** Prince decided that U006 is ambiguous, and it was removed. This experiment was not scored again without it.

## E011: Gemini as judge (2026-12-26)

- **Question:** does a language model find unsupported claims better than the small local model?
- **Data:** the 236 claims of E009, 84 of them wrong. 102 are real claims of Gemini (2 wrong), 134 were written by the assistant for this test. **All labels are drafts, 0 checked by a person.**
- **Where:** Prince's laptop, `gemini-3.5-flash-lite`, 30 calls. Recorded cost $0 (free tier).
- **Command:** `uv run python -m circulartrail.verify.cli judge`. Full table: `evaluation/results/claims_v1/report.md`, verdicts: `judge.json`.

| | Judge (Gemini) | Local model, as in the app |
|---|---|---|
| Wrong claims found (recall) | 99% | 51% |
| Flagged claims that are wrong (precision) | 98% | 98% |
| Right claims flagged (false alarms) | 1.3% | 0.7% |
| Real claims only: wrong ones found | 1 of 2 | 0 of 2 |
| Real claims only: right ones flagged | 1 of 100 | 1 of 100 |

- **Cohen's kappa:** 0.97 between the judge and the draft labels, 0.56 between the judge and the local model.
- **Caution:** the assistant wrote the invented claims and all labels. A language model may find such mistakes easy, so 99% says little about real mistakes. Of those we have two.
- **The real mistake it missed (C236):** the claim names the wrong Government order, but its clause does contain the name of that order. The judge called it supported.
- **Conclusion:** **not switched on for now.** It costs one more Gemini call for each answer, on a free limit of 500 a day. The evidence on real mistakes is two claims. And E012 shows that most answers which are not right have a problem that a check of single claims cannot see. The code is ready (`JudgeVerifier`), so this can be reversed.
- **Not measured:** the judge on whole answers, and on labels checked by a person.

## E012: Answers with the reranker and the warnings (2026-12-27)

- **Question:** do the answers improve now that the search has a reranker (E008), and do the warnings help?
- **Data:** as E002 and E007: 100 answerable questions and 25 that must be refused. **The answer labels are drafts.**
- **Where:** Prince's laptop, `gemini-3.5-flash-lite`, 160 new replies. Recorded cost $0 (free tier).
- **Command:** `uv run python -m circulartrail.answering.cli eval`

| Measure | E002, 16 sources | E007, + links | E012, + reranker + warnings |
|---|---|---|---|
| Correct answers | 80% | 80% | **80%** |
| Key facts found | 84.3% | 84.7% | 84.6% |
| Answers with an outdated fact | 0% | 0% | 0% |
| Answers citing a clause not in force | 0% | 0% | 0% |
| Citation precision | 92.3% | 92.3% | 94.5% |
| Citation recall | 78.7% | 78.8% | 80.0% |
| A right clause was among the sources | 94% | 94% | 94% |
| Refusal precision / recall | 88.9% / 96% | 88.9% / 96% | 85.7% / 96% |
| Claims removed by the checks | 3 | 3 | 2 |
| Claims shown with a warning | | | 1 |
| Tokens per question, in / out | 4424 / 240 | 4473 / 244 | 4323 / 239 |

- **Changed sides since E007:** D080, D087 and D088 became right. D007, D055 and D062 became wrong. For D055 the right clause is no longer among the sources. For the other two it is.
- **Not right:** 20 questions. 4 are refusals (D001, D009, D012, D032), 16 are wrong or incomplete.
- **The assistant's reading of these 16 (an opinion, not a measurement):**

| Reading | Questions |
|---|---|
| Incomplete: something the rule asks for is missing | 8: D005, D007, D018, D034, D056, D061, D062, D063 |
| Beside the question: a true rule that does not answer it | 2: D021, D055 |
| Says something wrong | 1: D093 names the order of 2007, not the one of 2 February 2021 |
| The label may be too strict | 5: D041, D043, D045, D066, D067 |

- **D045 needs a person:** the answer says the account must be closed if the customer refuses in writing. Paragraph 43 says exactly that. The label accepts only the temporary stop.
- **Warnings:** one, on D058, and it is a false alarm. None of the 16 answers got a warning. Missing facts cannot be seen by a check that reads one claim at a time.
- **A quote can come from the parent clause:** the check accepts that on purpose, for list items. In 6 of 157 claims the quote needs text of the parent. For D093 this makes the citation misleading: it names Annex II/6.2, but the quote stands in the opening part of Annex II.

| Step | P50 | P95 |
|---|---|---|
| Search terms (Gemini) | 1.4 s | 32.6 s |
| Search with reranker and links | 3.8 s | 6.4 s |
| Writing (Gemini) | 1.4 s | 2.9 s |
| Claim check | 0.4 s | 1.9 s |
| Whole question | 10.2 s | 43.7 s |

- **Read the times with care:** 160 of 161 search-term times come from replies saved on 25 December, a slow day. The writing times are from 27 December. So the 43.7 s mix two days. One question through the API on 26 December took 168 s, 160 s of it in two Gemini calls.
- **Conclusion:** better ranking (E008) did not give more right answers here. The reranker stays: it helps the search and does no clear harm to the answers. It costs time for each question (about 0.8 s when measured alone in Phase 5).
- **Not measured:** how much the results move when the same run is repeated, the 20 link questions, and the reranker's effect without the warnings.

### Checked answer key (27 December)

Prince went through all 125 rows of `answer_dev_v1.csv`: 113 accepted, 11 keys changed, 1 question removed. The set now has 124 questions, 100 answerable and 24 not, and every row is `verified`. The table above keeps the scores with the old key.

**What changed in the key**

| Reason | Questions |
|---|---|
| Weak key: the word was already in the question, or nearly any answer on the topic would contain it | D008, D013, D031, D078, D079, D091, D095, D096 |
| Weak key: one fact stood for a whole clause | D060 |
| Too strict: the key asked for more than the question | D066 (a plain "no, not every member" is now enough), D067 (the 30 days are no longer needed) |
| Ambiguous question, removed | U006: "small accounts" is a term for banks, but a reader may mean the simplified NBFC accounts of paragraph 28 |

**Scores before and after.** No answer was written again: the same saved replies were scored with the new key.

| Setup | Right, old key | Right, checked key | Refused, old | Refused, checked |
|---|---|---|---|---|
| App now: reranker, links, warnings (E012) | 80 of 100 | **82 of 100** | 24 of 25 | **24 of 24** |
| E007: links, no reranker | 80 | 82 | 24 of 25 | 24 of 24 |
| E002: 16 sources, date filter | 80 | 82 | 24 of 25 | 24 of 24 |
| E002: 16 sources, **no dates** | 68 | 70 | 23 of 25 | 23 of 24 |
| E002: 8 sources | 70 | 72 | 24 of 25 | 24 of 24 |

- **Which numbers may be compared:** the no-date run is the older setup without links and without the reranker. The like-for-like pair is E002 with and without dates: **82 against 70**. The app of today also has 82, so the sentence "82 against 70" holds either way. Do not say that the reranker or the links are part of that gap.
- **In every setup exactly two answers changed sides:** D066 and D067, from wrong to right. The nine stricter or clearer keys changed no result. The gap between the setups stays at 12.
- **Read this with care:**
  - Both changes that matter raise the score. They were decided by reading the question, but after the mistakes of the app were known.
  - The app failed U006. So 24 of 24 comes from removing a question, not from a better app.
  - For many rows Prince had the assistant's opinion in view. That is weaker than an independent check.
  - These are dev scores. The system was changed after reading mistakes on these same questions. The 150 test questions are unchecked and have never been run.
- **What key facts still cannot see:** D079 counts as right, because the answer says that beneficial owners must be identified. But it adds "where sub-accounts are not used", and paragraph 42(d) says the opposite: where there *are* sub-accounts. Some keys also accept a plain "no" or "not", which many sentences contain.
- **D045 stays wrong.** Prince accepted its key, although the answer matches another sentence of paragraph 43.
- **Commands:** `uv run python -m circulartrail.answering.cli eval` for the app (0 new Gemini replies, all from the saved ones). The older runs were scored from their saved `answers.json` in git (commits `f4cf33a`, `3e20a31`, `1864755`) with the same rule as the program. The files in `evaluation/results/answer_dev_v1/no-date` still show the old key.

## E013: Fine-tuned search models against ready-made ones (2026-12-27)

- **Question:** does training on our own documents improve the embedding model or the reranker? And can a reranker learn dates, so that no date filter is needed?
- **Training:** 2,646 questions written by Gemini, 15 models (5 topic folds, 3 kinds), trained by Prince on a free Google Colab GPU. Cost $0. Each question is scored by the model that never saw its topic.
- **Data:** `retrieval_dev_v1.csv` (100 questions, checked by Prince) and `links_dev_v1.csv` (20, **draft labels**).
- **Command:** `uv run python experiments/fine_tuning/evaluate.py scores.npz`, run in the cloud workspace. Files: `evaluation/results/fine_tuning_v1`.
- **Check:** the ready-made setups give the same numbers as on the laptop (0.738 and 0.751 for the setup in the app).

| nDCG@10 | 100 general questions | 20 link questions (draft) |
|---|---|---|
| Search, ready-made models, no reranker | 0.700 | 0.611 |
| Search, tuned embeddings, no reranker | 0.712 | 0.653 |
| **Search, ready-made reranker (in the app)** | **0.738** | **0.751** |
| Search, tuned reranker | 0.720 | 0.870 |
| Both tuned | 0.716 | 0.869 |

| Comparison | General (95% interval) | Links (95% interval) |
|---|---|---|
| Tuned embeddings alone | +0.025 (-0.036 to +0.086), not clear | +0.105 (+0.021 to +0.195) |
| Tuned embeddings inside the search | +0.012 (-0.027 to +0.054), not clear | +0.042 (-0.043 to +0.135), not clear |
| Tuned reranker against ready-made | -0.018 (-0.051 to +0.016), not clear | +0.119 (+0.039 to +0.219) |
| Both tuned against ready-made reranker | -0.021 (-0.059 to +0.017), not clear | +0.118 (+0.039 to +0.217) |

- **All 120 questions together:** tuned against ready-made reranker +0.005 (-0.028 to +0.037). 25 better, 17 worse.
- **Where the tuned reranker loses:** the 20 questions of the type "changed" drop from 0.862 to 0.758 (5 worse, 0 better). A right clause is found in the top 10 more often (91 instead of 89 of 100), but it stands on place 1 less often (MRR 0.686 instead of 0.720).
- **Where it wins:** 9 of 20 link questions are better, none worse. That set is small, its labels are unchecked, and it was written from the links.

**Can a model learn dates?** Search without the date filter, 100 general questions:

| Setup | nDCG@10 | First hit was not in force |
|---|---|---|
| No date filter | 0.486 | 62% |
| Ready-made reranker reads the dates as text | 0.533 | 52% |
| Reranker trained on dates | 0.690 | **13%** |
| Date filter in the database, no reranker | 0.700 | **0%** |

- The trained model did learn a lot about dates (+0.205, +0.147 to +0.265). But for 13 of 100 questions its first hit is a rule that did not apply. For a compliance tool that is too many, and the filter costs nothing.
- **Conclusion:** the app keeps the ready-made models and the date filter (ADR-027). On the checked questions, fine-tuning shows no gain.
- **Possible reasons, not tested:** generated questions are cleaner than ours; two epochs and one learning rate were tried, nothing was tuned; 100 questions cannot show a small gain.
- **Limits:** many comparisons on the same dev questions, so a single interval above zero is weak evidence. The effect on answers was not measured. No final model was trained on all topics, and none was exported.

## E014: The final test (2026-12-27)

- **Question:** how good are search and answers on questions that never influenced the system?
- **Data:** `retrieval_test_v1.csv` (110) and `answer_test_v1.csv` (110 with an answer, 40 without), all checked by Prince with the assistant's help. 39 answer keys were rewritten before the run.
- **Commands:** `uv run python -m circulartrail.retrieval.cli eval --set test`, then `uv run python -m circulartrail.answering.cli eval --set test`. The second one stopped at its limit of calls per run and continued with saved replies.
- **Model:** gemini-3.5-flash-lite, free tier, $0.
- **Rule:** nothing in the code, prompts, thresholds or labels was changed after a result was seen.

| Answers | Result | 95% interval (Wilson) |
|---|---|---|
| Right | 92 of 110, 83.6% | 75.6% to 89.4% |
| Unanswerable and refused | 39 of 40, 97.5% | 87.1% to 99.6% |
| Current rules | 67 of 79, 84.8% | 75.3% to 91.1% |
| Historical rules | 13 of 17, 76.5% | 52.7% to 90.4% |
| Changed rules | 12 of 14, 85.7% | 60.1% to 96.0% |

No answer had an outdated fact or cited a clause that was not in force. Citation precision 93.4%, recall 82.2%. Refusal precision 78.0% (39 of 50). Gemini's time per question: median 5.4 s, P95 42.2 s.

| Search, nDCG@10 | Test (110) |
|---|---|
| Hybrid, no dates | 0.525 (first result outdated: 60.9%) |
| Hybrid + date | 0.750 |
| + links | 0.732 |
| + reranker | 0.799 |
| **+ reranker + links (in the app)** | **0.769** |

| Comparison | Change | 95% interval |
|---|---|---|
| Date filter | +0.225 | +0.186 to +0.267 |
| Hybrid against BM25 | +0.069 | +0.024 to +0.116 |
| Hybrid against dense | +0.060, not clear | -0.002 to +0.121 |
| Parents' context | +0.077 | +0.014 to +0.147 |
| Links | -0.018, not clear | -0.040 to +0.002 |
| Reranker | +0.049, not clear | -0.008 to +0.104 |

- **Mistakes:** 18 wrong answers. 11 are refusals. In 12 no right clause was among the sources. 4 had the right clause and left out facts. The one missed refusal (V029) gave the limit for Aadhaar OTP accounts as a general lending limit.
- **The claim checks** removed nothing and warned about nothing in this run.
- **Weak spot:** the 14 questions about changed rules reach 0.519 in the search of the app, and 0.698 without reranker and links. Small group, no conclusion.
- **Do the rewritten keys matter?** The same answers get 91 of 110 with the older keys.
- **Conclusion:** the date filter is confirmed. The gains from reranker and links are not. The setup stays as it is, because choosing by test scores would be tuning on the test set.
- **Not finished:** the same test without dates stopped at 42 of 150 questions at the free daily limit. No numbers from it are used.
- **Limits:** one run, one model, one day. The labels were not checked independently.

## E015: Do the reranker and the links help? A 2x2 ablation (2026-12-29)

- **Question:** E014 did not confirm a gain from the reranker (Phase 5) or the links (Phase 4). Do they help, alone or together?
- **Setups:** base (hybrid + date + context), + reranker, + links, + both (the app). Nothing was tuned.
- **Data:** 110 test questions (main result), 100 dev questions (they were used to choose the setup, so they can only support), 20 link questions (written from the links, never mixed with the others; checked by Prince after the first run, see below).
- **Commands:** `python experiments/ablation/reranker_links.py search`, then `... analyse`. Laptop, CPU, $0, no language model. Files: `evaluation/results/ablation_v1` (`report.md` has every table).
- **Check:** all 920 nDCG@10 values are the same as in the saved runs of E001, E003, E008 and E014.
- **Not a fresh test:** the averages of the four setups on the test set were known since E014. The plan and the rule below were written before this run, but after those averages were seen. The test set has now been read a second time, for analysis only.
- **Rule set in advance:** a gain or loss counts as shown only if p < 0.05 on test after Holm's correction for six comparisons, and dev points the same way.
- **Method:** questions that share a right clause are resampled together (106 groups of 110 questions), so the intervals differ a little from E014. p-values come from a sign-flip permutation test.

| nDCG@10 | Test (110) | Dev (100) | Links (20) |
|---|---|---|---|
| base | 0.750 | 0.696 | 0.505 |
| + reranker | **0.799** | **0.770** | 0.485 |
| + links | 0.732 | 0.700 | 0.611 |
| + both (in the app) | 0.769 | 0.738 | **0.751** |

| Comparison on test | Change | 95% interval | p, Holm | Better / same / worse | Shown? |
|---|---|---|---|---|---|
| Reranker, no links | +0.049 | -0.012 to +0.108 | 0.490 | 32 / 62 / 16 | no |
| Reranker, with links | +0.037 | -0.025 to +0.098 | 0.684 | 32 / 60 / 18 | no |
| Links, no reranker | -0.018 | -0.040 to +0.002 | 0.490 | 1 / 101 / 8 | no |
| **Links, with reranker** | **-0.030** | **-0.050 to -0.012** | **0.002** | **0 / 98 / 12** | **yes, a small loss** (dev: -0.032) |
| Both against base | +0.019 | -0.044 to +0.080 | 0.684 | 30 / 59 / 21 | no |
| Interaction | -0.012 | -0.031 to +0.006 | 0.684 | 3 / 98 / 9 | no |

**What the answer model sees.** The app gives Gemini 16 sources, so it matters more whether a right clause is among them than on which place:

| A right clause among the 16 | Test | Dev |
|---|---|---|
| base | 103 of 110 | 90 of 100 |
| + reranker | 103 | 91 |
| + links | 103 | 89 |
| + both | 103 | 91 |

- **Why links cost places:** after reranking there is one main list. A linked clause that is already in it gets points from two lists and jumps up. In 8 of the 12 worse test questions the right clause fell from place 1 to place 2 or 3. With the reranker, links changed Recall@16 for no test or dev question.
- **Answers (dev, saved replies, checked key):** 82 of 100 right with base (E002), with links (E007) and with both (E012). Base to links: no question changed. Links to both: 3 gained, 3 lost (p = 1.0). E012 also added the claim warnings. These replies used Gemini's extra search terms, which this ablation leaves out, so 94 of 100 there and 90 here are not the same measure.
- **Test and dev together (exploratory, dev favours the chosen setup):** reranker without links +0.061 (+0.020 to +0.102); with links +0.037 (-0.005 to +0.079); links after the reranker -0.031 (-0.048 to -0.015).
- **Link questions:** with the reranker on, links raise nDCG@10 from 0.485 to 0.751 (+0.267, +0.145 to +0.347) and Recall@16 from 0.571 to 0.892 (+0.321, +0.137 to +0.441). 14 questions got better, 5 stayed the same, 1 got worse (nDCG@10). After Holm's correction p is 0.054 for nDCG@10 and 0.181 for Recall@16. There are only 13 independent groups.

**Conclusion**

| Part | Verdict | State |
|---|---|---|
| Links, general questions | No gain. After the reranker, a small loss in the order and no change in Recall@16 | settled for these questions |
| Links, questions that need two clauses | Large gain on 20 checked questions | **supported, not confirmed:** a small set, written to need links and used to choose the settings |
| Reranker, search order | Positive on test and dev, not confirmed on test | **unresolved:** too few questions |
| Reranker, answers | No more right answers on dev | measured on dev only, not on test |

- **How many questions would settle the reranker?** With 110 the test can reliably see (80% power) a change of about 0.086 or more. To see 0.049 it needs roughly 340 questions. "Not shown" does not mean "no effect".
- **The app is not changed.** Choosing a setup by its test score would be tuning on the test set.
- **Proposed, not built and not tested:** put linked clauses *behind* the reranked list, after its first places, and not fuse them into it. It should be chosen on new dev questions.
- **Exploratory only:** the 14 changed-rule test questions go from 0.698 to 0.554 with the reranker, but the 20 on dev go from 0.806 to 0.881. The directions disagree, so this says nothing yet.

### Checked link labels (29 December)

- Prince went through the 20 rows of `links_dev_v1.csv` with the clause texts beside them and accepted all 20. No label changed. L009 was looked up first, the other 19 after that.
- The app's search evaluation and the 16-source search were run again for these questions. Every score and every ranking is the same as before. That is expected: only the status of the labels changed, not the labels.
- **What this changes:** the numbers no longer rest on unchecked labels. **What it does not change:** 20 questions in 13 groups, written from the links by the assistant. They show what links do when a question needs them, not how often users ask such questions.
- Prince saw the suggested labels while checking. That is weaker than an independent check.
- The same labels were used in E003, E008 and E013, whose text still calls them drafts, as they were at that time.
