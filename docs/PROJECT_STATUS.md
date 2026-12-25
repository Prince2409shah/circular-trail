# Project status

Last updated: 2026-12-25.

## Current phase

Phase 3 (cited answers), on branch `phase3-answers`. Task 3.1 (model client) is written; no real Gemini call has been made yet.

Phase 2 is complete in code, but **its gate is not closed:** a person still has to check the 100 evaluation questions. Two manual checks from Phase 1 are also open.

## Completed

- Phase 0: uv project, typed config with cost guards, Docker Compose (Postgres 16 on 5433, Qdrant 1.20.1 on 6333), ruff, mypy strict, pytest, pre-commit, GitHub Actions CI.
- Phase 1: schema (migrations 0001 to 0004), RBI HTML parser, amendment links from footnotes, clause versions over time, 2016 to 2025 clause mapping, one-command `ingest`.
- Phase 2: searchable text with parents' context, dated search units, BM25 and dense search in one Qdrant index, date filter, rank fusion, metrics, 100 draft questions, one `eval` command (ADR-007 to 009).
- Phase 3.1: `circulartrail.llm`, a Gemini client behind one interface, with a budget and saved replies (ADR-010).

## Actually tested

- Phase 2 on the Windows laptop (2026-12-25): mypy, 169 unit and 39 integration tests passed. Two `eval` runs on fresh indexes gave byte-identical scores. Results: `docs/EXPERIMENT_LOG.md`, E001.
- Phase 1 gate on the laptop (2026-12-21): two `ingest` runs gave identical fingerprints. The dev database holds 1,230 clause versions, 165 amendment links and 398 clause links.
- CI has only run the Phase 0 skeleton (commit `ebb4194`). Later phases are not pushed.

## Not done / known gaps

- **Phase 2 gate:** 0 of 100 questions checked by a person. Until then every retrieval number is a draft.
- 13 of 100 questions find no right clause in the top 10, partly because everyday words miss defined terms ("video KYC" against "V-CIP").
- Clauses without their own footnote are dated from 2016, even if their parent was inserted later (5A came in October 2023, 5A(a) is stored from February 2016).
- 63(9)(iv) of the 2025 Direction has no wording between 28 November and 28 December 2025.
- Annex IV (19,550 characters) is cut for dense search.
- Phase 1 manual checks: the 100-footnote gold sheet is not labelled, so extraction precision and recall are not measured; the 20-paragraph spot check is not recorded as done.
- 68 periods where no source gives a clause's wording; 106 NBFC clauses with no confident match to 2016.
- Duplicate paths inside Annexes II and III (C1.9 in `docs/learning/CHALLENGES_AND_SOLUTIONS.md`); annex decimals such as "Annex II/3.1" are treated as children of the annex.

## Budget

$0.00 spent of $10.00.

## Exact next task

Phase 3.2: find the date in a question and rewrite everyday words into the regulator's terms. In parallel, Prince adds a free Gemini key to `.env` and checks the 100 questions in `evaluation/datasets/retrieval_dev_v1.csv`.
