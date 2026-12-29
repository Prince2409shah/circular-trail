# CLAUDE.md

CircularTrail: time-aware regulatory RAG over RBI KYC directions. Student learning project for AI/ML interviews.

## Non-negotiables

- Budget: $10 total. Never make a paid API call or create a billable resource without Prince's explicit approval. Keep `CT_ALLOW_PAID_LLM_CALLS=false` unless approved. Update `docs/BUDGET_TRACKER.md` for any spend.
- Honesty: never fabricate results or metrics. Distinguish tested from expected.
- Read `docs/PROJECT_STATUS.md` and `docs/ARCHITECTURE_DECISIONS.md` before starting work.

## Workflow

- One component at a time; for major components: explain, plan, implement, test, then wait for Prince's approval.
- Branch per component, merge via pull request.
- Minor tasks: concise explanations only.
- After each session update `docs/PROJECT_STATUS.md`; log real errors in `docs/DEBUGGING_LOG.md`, experiments in `docs/EXPERIMENT_LOG.md`, decisions in `docs/ARCHITECTURE_DECISIONS.md`.

## Environment

- Windows 11, PowerShell, repo at `C:\dev\circular-trail`. 16 GB RAM (often low), no NVIDIA GPU: train on Kaggle/Colab only.
- Services: `docker compose up -d` (Postgres on 127.0.0.1:5433, Qdrant on 6333).
- Checks: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy src tests`, `uv run pytest`, `uv run pytest -m integration`.

## Code rules

- Python 3.12, type hints, mypy strict, ruff.
- All settings via `circulartrail.config.Settings` (env prefix `CT_`); no secrets in code.
- Tests must not call real LLM APIs; use fixtures/mocks.
