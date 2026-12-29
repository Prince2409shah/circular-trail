# Project status

Last updated: 2026-12-29.

## Current phase

Phase 8 (final evaluation, demo, hosting) is in progress on branch `phase8-final`. Prince checked all 150 test labels on 27 December, and the final run was made the same day. **Answers:** 92 of 110 right (83.6%, 95% Wilson interval 75.6% to 89.4%), and 39 of 40 unanswerable questions refused (97.5%, 87.1% to 99.6%). No answer had an outdated fact or cited a clause that was not in force. **Search:** nDCG@10 0.769 with the app's setup; the date filter adds 0.225. The comparison without dates stopped at Gemini's daily limit after 42 of 150 questions, so it has no result yet. Nothing was changed after the results were seen. Prince wants the site online behind a login, for Prince only. The login (ADR-029) and the server package are built and tested on branch `phase8-online`. On 29 December the plan changed from an Oracle server to Google Cloud Run and Neon (ADR-030, `docs/DEPLOYMENT.md`). It is online since that evening, behind the login.

Phase 7 (API and web page) is complete in code, on branch `phase7-api-web`. The page answers questions with live progress, compares a clause on two dates and shows quality and speed. One real question was answered by Gemini through the API (26 December, correct, 168 seconds because Gemini was slow), and P50 and P95 of all steps are measured (E012). On 27 December Prince asked a question on the page and got a real Gemini answer (right, with the right clause). **This closes its gate.** The test showed that the page hid when a clause's history may be incomplete. The page now warns; the missing link behind it is still open (see known gaps). The new page files load without missing parts.

Phase 6 (checking claims) was started before Phase 5 was finished, because Phase 5 waits for the free daily limit. Branch `phase6-verification`. A local model warns about claims that their clause seems to contradict (E009, draft labels). The Gemini judge is measured and not switched on (E011, ADR-024). With the warnings on, 82 of 100 dev answers are right with the checked answer key (E012), the same as without them, and the only warning was a false alarm. Better refusals are built (section 6.5 of the Phase 6 guide, E010), and 0 of 236 labels are checked, so the gate is open.

Phase 5 (reranking and fine-tuning) is in progress. The reranker and the topic split are done and tested. Fifteen models were trained on Colab on 27 December and compared with the ready-made ones on held-out topics (E013). On the 100 checked questions they are not better, so the app keeps the ready-made models (ADR-027). **The comparison that the gate asks for is done.** Prince checked the 20 link questions on 29 December, no label changed.

Phase 4 (links and classifiers) is complete in code, on branch `phase4-graph`. Its gate (search with and without links, the graph store decision, the classifier against a language model) is measured in E003 to E005. The search labels are checked since 29 December. The 189 question-type labels are still drafts.

Phase 3 (cited answers) is complete in code and measured (E002). Prince checked the dev answer labels on 27 December: 124 of 124 (11 keys changed, 1 question removed). With the checked key, 82 of 100 answers are right with the date filter and 70 without it, and 24 of 24 unanswerable questions are refused. **The gate is closed for the dev set.** The 150 test labels were checked later the same day (Phase 8).

Phase 2: the 100 dev questions are checked, and the confirming `eval` run on 26 December gave the same numbers. The gate of Phase 1 (two manual checks) is also open.

## Completed

- Phase 0: uv project, typed config with cost guards, Docker Compose (Postgres 16 on 5433, Qdrant 1.20.1 on 6333), ruff, mypy strict, pytest, pre-commit, GitHub Actions CI.
- Phase 1: schema (migrations 0001 to 0004), RBI HTML parser, amendment links from footnotes, clause versions over time, 2016 to 2025 clause mapping, one-command `ingest`.
- Phase 2: searchable text with parents' context, dated search units, BM25 and dense search in one Qdrant index, date filter, rank fusion, metrics, 100 draft questions, one `eval` command (ADR-007 to 009).
- Phase 3: a Gemini client behind one interface, with a budget and saved replies (ADR-010); dates read by rules and search terms added by the model (ADR-011); claims with exact quotes, checked by code (ADR-012); the LangGraph pipeline (ADR-013); answer metrics, 124 dev questions (checked) and 150 test questions (drafts) (ADR-014).
- Phase 4: references between clauses (ADR-015), search that follows them (ADR-016), PostgreSQL kept after a test against Neo4j (ADR-017), trails and comparisons without a model (ADR-018), a question-type classifier (ADR-019).

- Phase 5 so far: a local reranker before links are followed (ADR-020), a split by topic (ADR-021), tools that write training questions and export data, and a Colab notebook rehearsed with tiny models only (ADR-022).

- Phase 6 so far: 236 draft-labelled claims, three local entailment models compared, warnings in the app (ADR-023, ADR-024), a Gemini judge that is measured and not switched on, answers measured with reranker and warnings.

- Phase 7: a FastAPI server with server-sent events, request and model-call limits, local traces (ADR-026), and a Next.js page sent by the same server (ADR-025).

## Actually tested

- Hosting package for Cloud Run, 29 December, on the laptop: ruff, mypy, 402 unit and 48 integration tests passed. The image ran with 1 CPU and 2 GB: 16 seconds to the first page, 1.3 GB at most. 360 searches gave the same clauses in the same order with the index in a folder as with the Qdrant server. On the real site the login wall and the limit on guessing were checked. Not checked yet: the two questions of step 5 in `docs/DEPLOYMENT.md`.

- E015, 29 December, on the laptop: the 2x2 ablation reproduced all 920 saved search scores. mypy and all 397 unit tests passed, and ruff is clean on the new files. The integration tests were not run again, because no search or storage code changed.

- Login and server package, 27 December, in a cloud workspace: the image builds, `deploy/setup.sh` ran to the end without the search index, and through Caddy login, logout, the limit on guessing and live progress worked in a browser. Not tested: the search index and a real answer inside the container, an ARM server, a public certificate.
- Phase 8, 27 December, on the laptop: ruff on the changed files, mypy, 381 unit and 48 integration tests passed. Search test on 110 and answer test on 150 checked questions (`evaluation/results/retrieval_test_v1`, `answer_test_v1/full`).
- Phase 7: on the Windows laptop (2026-12-25), mypy, 375 unit and 48 integration tests passed.
- Phase 6 so far: On the Windows laptop (25 Dec 2026): mypy clean, 360 unit and 45 integration tests passed. Ruff reports 7 errors, all in lines of uncommitted study comments.
- 27 December, after the key was checked: the evaluation of the app ran again on 124 questions (0 new Gemini replies, all from the saved ones). On the laptop, ruff on the changed files, mypy, all 379 unit and 48 integration tests passed.
- 26 and 27 December: one real question through the API; the judge (E011); 125 dev questions with reranker and warnings (E012). A new unit test checks that the training export never trains on what a fold is tested on. On the laptop, mypy and all 379 unit tests passed; the integration tests were not run again.
- Phase 5 so far: on the Windows laptop (2026-12-25), mypy, 340 unit and 45 integration tests passed. Search with the reranker is measured in E008.
- Phase 4: on the Windows laptop (2026-12-25), mypy, 317 unit and 45 integration tests passed. Ruff reports 7 errors, all in lines of uncommitted study comments. `ingest` stored 200 references (764 links in total).
- Phase 3: on the Windows laptop (2026-12-25), mypy, 259 unit and 39 integration tests passed, and the search index was rebuilt. No test calls a real model.
- Phase 3 with Gemini 3.5 Flash-Lite on the laptop (2026-12-25): three evaluations of 125 dev questions; a fourth one with links after Phase 4 (E007).
- Phase 2 on the Windows laptop (2026-12-25): mypy, 169 unit and 39 integration tests passed. Two `eval` runs on fresh indexes gave byte-identical scores. Results: `docs/EXPERIMENT_LOG.md`, E001.
- Phase 1 gate on the laptop (2026-12-21): two `ingest` runs gave identical fingerprints. The dev database holds 1,230 clause versions, 165 amendment links and 398 clause links.
- CI has only run the Phase 0 skeleton (commit `ebb4194`). Later phases are not pushed.

## Not done / known gaps

- **Reranker and links (E015, 29 December):** on general questions links give no gain, and after the reranker they make the order slightly worse (nDCG@10 -0.030 on test). **Unresolved:** the reranker's gain (+0.049 on test, not confirmed; about 340 questions would be needed) and how often real questions need links. On the 20 questions written for it, now checked, links help (+0.267, +0.145 to +0.347), but the set is small. The app is unchanged.

- Phase 5: the tuned reranker is better on the 20 link questions (+0.119), and those labels are now checked, but the set is small (E013). No tuned model was exported.
- **Phase 3 labels:** 124 of 124 dev answer labels and 150 of 150 test labels are checked. 39 test keys were reworded before the run; with the earlier keys the score would be 91 instead of 92 of 110. For many dev rows Prince had the assistant's opinion in view, so this is weaker than an independent check.
- Key facts cannot see a wrong detail: D079 counts as right although the answer states one condition the wrong way round (E012).
- About half of the wrong test claims get no warning from the new check (E009). It found neither of the 2 wrong claims among Gemini's real ones, and on 125 dev questions its only warning was a false alarm (E012).
- **Incomplete answers are the largest group of mistakes:** 8 of the 14 wrong or incomplete dev answers leave out something the rule asks for (the assistant's reading, E012). No check looks for missing facts.
- A quote may come from the parent of the cited clause. In 6 of 157 claims it does, and for D093 that makes the citation misleading (E012).
- The search terms added by the model are not measured on their own (setup `no-terms`).
- Following links did not change the answers on the 125 dev questions (82 of 100 right before and after with the checked key, E007). The 20 link questions have not been answered by the model, so we do not know if links improve answers there.
- The question-type classifier is clearly weaker than Gemini (0.788 against 0.984 macro F1). Letting the search-terms call name the kind is proposed, not built.
- The compare and history routes have no evaluation set. The history route cannot find clauses that were deleted.
- What the reference patterns miss is not measured.
- **Phase 2 gate:** all 100 dev questions checked by Prince on 26 December, no label changed. For most rows they had the assistant's suggested answer in view, so this is weaker than an independent check. The confirming `eval` run with the checked file ran on 26 December: every score is the same as on 25 December. The 20 link questions were checked on 29 December, no label changed.
- 13 of 100 questions find no right clause in the top 10, partly because everyday words miss defined terms ("video KYC" against "V-CIP").
- Clauses without their own footnote are dated from 2016, even if their parent was inserted later (5A came in October 2023, 5A(a) is stored from February 2016).
- 63(9)(iv) of the 2025 Direction has no wording between 28 November and 28 December 2025.
- Annex IV (19,550 characters) is cut for dense search.
- Phase 1 manual checks: the 100-footnote gold sheet is not labelled, so extraction precision and recall are not measured; the 20-paragraph spot check is not recorded as done.
- **Open, found on 27 December:** for 5(1)(iv)(a) of the 2025 Direction the page cannot show how the rule changed. The limit was 25% until 28 April 2023, in clause 3(a)(iv)(a)(1) of the 2016 Direction. The two clauses are not linked. Since 27 December the page warns that the history may be incomplete, as the command line does; the missing link itself is not fixed.
- 68 periods where no source gives a clause's wording; 106 NBFC clauses with no confident match to 2016.
- Duplicate paths inside Annexes II and III (C1.9 in `docs/learning/CHALLENGES_AND_SOLUTIONS.md`); annex decimals such as "Annex II/3.1" are treated as children of the annex.

## Budget

$0.00 recorded of $10.00. The program cannot see whether the key's Google project has billing. If it does, the runs of 25 Dec cost about $0.75 or less in total.

## Exact next task

1. Decide what to do about the missing link between 5(1)(iv)(a) of 2025 and 3(a)(iv)(a)(1) of 2016 (known gaps). The page already warns.
2. Prince checks the 236 labels of `claims_dev_v1.csv` (E6.1). Then run `verify.cli report` again (saved replies are reused).
3. After 13:30 on 28 December: finish the comparison without dates with `answering.cli eval --set test --setup no-date` (saved replies are reused). Then commit its results.
4. Ask the two questions of step 5 in `docs/DEPLOYMENT.md` on the real site.
5. Before 30 March 2027: decide whether to upgrade the Google account. Otherwise the site stops.
