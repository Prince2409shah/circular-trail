# Debugging log

Real problems only: symptom, root cause, fix, lesson.

## 2026-12-19: integration tests fail with "password authentication failed"

- **Symptom:** `uv run pytest -m integration` failed: Postgres said `password authentication failed for user "circulartrail"`, Qdrant refused the connection.
- **Root cause:** two separate issues. (1) Docker Desktop was not running, so neither container existed (`open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified`). (2) A PostgreSQL 18 server installed directly on Windows (`postgresql-x64-18`) owns port 5432, so the test reached *that* server, which rejected our credentials.
- **Fix:** start Docker Desktop; map the container to host port 5433 via `CT_POSTGRES_PORT` in `.env` and `docker-compose.yml`.
- **Lesson:** a "wrong password" error while your own container is down means a different server answered. Check who is listening (`Get-NetTCPConnection -LocalPort 5432`) before debugging credentials.

## 2026-12-19: Docker Desktop crashes at startup

- **Symptom:** Docker Desktop showed an error and stopped during startup.
- **Root cause:** it could not remove a leftover file (`dockerInference`) from 7 December under `%LOCALAPPDATA%\Docker\run`.
- **Fix:** with Docker closed, rename the folder (`Rename-Item "$env:LOCALAPPDATA\Docker\run" "run-old-20261219"`), then restart the computer; Docker started normally. Avoided "Reset to factory defaults", which deletes all images and volumes.
- **Lesson:** prefer reversible fixes (rename, not delete) on tool state you do not own.

## 2026-12-19: project inside OneDrive

- **Symptom/risk:** project in `OneDrive\Desktop`; OneDrive would sync `.venv` (166 MB) and `.git`, risking file locks.
- **Fix:** moved to `C:\dev\circular-trail`, `.venv` rebuilt with `uv sync --locked`.
- **Lesson:** keep build artifacts out of sync folders.
