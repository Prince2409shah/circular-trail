# Project status

Last updated: 2026-12-20.

## Current phase

Phase 0 (setup and corpus spike): **complete pending review of these docs.**

## Completed

- Repo skeleton: uv project, typed config with cost guards, Docker Compose (Postgres 16 on 5433, Qdrant 1.20.1 on 6333), ruff, mypy strict, pytest, pre-commit, GitHub Actions CI.
- Local setup on Windows 11 in `C:\dev\circular-trail`.
- Corpus spike: see `docs/CORPUS_SPIKE.md`.
- First decision records (ADR-001 to ADR-005), budget tracker, debugging log.

## Actually tested

- Locally (Windows): ruff, ruff format, mypy, 4 unit tests, 2 integration tests (Postgres `SELECT 1`, Qdrant list collections): all pass.
- CI (GitHub Actions, Linux): same checks pass on commit `ebb4194`.

## Not done / known gaps

- RBI crawl rules still unknown: fetching `https://www.rbi.org.in/robots.txt` with a script from Prince's machine on 2026-12-20 returned HTTP 418 "Unauthorised Access". Next: open it in a normal browser.
- Footnote list and repeal chapter of the KYC directions not yet extracted.
- No ingestion code yet.

## Budget

$0.00 spent of $10.00.

## Blockers

- Automated download of RBI pages is on hold until access rules are confirmed (ADR-005). Fallback: download the small corpus by hand. This does not block the schema work below.
- Low free RAM (~0.9 GB with containers up): close browsers while working; `docker compose stop` when done.

## Exact next task

Phase 1, step 1: design the PostgreSQL schema for `documents`, `clause_versions` (with validity range) and `relations`, learning SQL basics on these tables, with the first Alembic migration.
