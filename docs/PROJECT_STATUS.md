# Project status

Last updated: 2026-12-20.

## Current phase

Phase 1 (clause-version store). Phase 0 (setup and corpus spike) and Phase 1.1 (database schema) are complete.

## Completed

- Repo skeleton: uv project, typed config with cost guards, Docker Compose (Postgres 16 on 5433, Qdrant 1.20.1 on 6333), ruff, mypy strict, pytest, pre-commit, GitHub Actions CI.
- Local setup on Windows 11 in `C:\dev\circular-trail`.
- Corpus spike: see `docs/CORPUS_SPIKE.md`.
- First decision records (ADR-001 to ADR-006), budget tracker, debugging log.
- Phase 1.1 schema: 5 tables (`instruments`, `source_files`, `provisions`, `provision_versions`, `relations`), Alembic migration `0001` applied to the local dev database, and two read queries (`provisions_as_of`, `amendment_chain`).

## Actually tested

- Locally (Windows), on merged `main`: ruff, ruff format, mypy, 4 unit tests and 17 integration tests (15 schema, 2 service) all pass.
- CI (GitHub Actions, Linux): the Phase 0 skeleton passed on commit `ebb4194`. Phase 1.1 has not run in CI yet (not pushed).

## Not done / known gaps

- RBI crawl rules could not be read: on 2026-12-20 robots.txt returned HTTP 418 to a script and "not authorized" in a normal browser. Collection is manual (ADR-006).
- First 4 RBI pages saved and listed in `corpus/manifest.csv`. The amendment circulars cited in the 2016 footnotes are not collected yet.
- Footnotes not yet extracted into structured data.
- No ingestion code yet; the dev database tables are empty.
- Known issue: `provisions_as_of` orders paths as text, so '10' comes before '2'. Fix in Phase 1.2 with a natural sort key.

## Budget

$0.00 spent of $10.00.

## Blockers

- Low free RAM (~0.9 GB with containers up): close browsers while working; `docker compose stop` when done.

## Exact next task

Phase 1.2: HTML parser and clause segmenter for the 4 saved RBI pages, loading instruments/source_files/provisions.
