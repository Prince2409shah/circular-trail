# Project status

Last updated: 2026-12-22.

## Current phase

Phase 2 (retrieval), on branch `phase2-retrieval`. Phases 0 and 1 are complete in code; two manual checks from Phase 1 are still open (see below).

## Completed

- Phase 0: uv project, typed config with cost guards, Docker Compose (Postgres 16 on 5433, Qdrant 1.20.1 on 6333), ruff, mypy strict, pytest, pre-commit, GitHub Actions CI.
- Phase 1: schema (migrations 0001 to 0004), RBI HTML parser, amendment links from footnotes, clause versions over time, 2016 to 2025 clause mapping, one-command `ingest`.
- Phase 2.1: `circulartrail.retrieval.context` builds the searchable text of a clause (ADR-007).

## Actually tested

- Phase 1 gate on the Windows laptop (2026-12-21): ruff, mypy, 122 unit and 37 database tests passed; two `ingest` runs gave identical fingerprints. The dev database holds 1,230 clause versions, 165 amendment links and 398 clause links.
- CI has only run the Phase 0 skeleton (commit `ebb4194`). Later phases are not pushed.

## Not done / known gaps

- Phase 1 manual checks: the 100-footnote gold sheet is not labelled, so extraction precision and recall are not measured; the 20-paragraph spot check is not recorded as done.
- 68 periods where no source gives a clause's wording; 106 NBFC clauses with no confident match to 2016.
- Duplicate paths inside Annexes II and III (C1.9 in `docs/learning/CHALLENGES_AND_SOLUTIONS.md`).
- Annex decimals such as "Annex II/3.1" are treated as children of the annex, not of "Annex II/3".

## Budget

$0.00 spent of $10.00.

## Exact next task

Phase 2.2: build dated search units from the database, one for each period in which both a clause's wording and its parents' wording stay the same. Then BM25, dense search, fusion, the evaluation set and metrics.
