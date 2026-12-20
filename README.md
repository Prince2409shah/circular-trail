# CircularTrail

Time-aware regulatory RAG over RBI circulars and Master Directions.
An informational research tool, not legal advice.

## Local setup (WSL2)

```bash
cp .env.example .env          # then edit values
uv sync                       # creates .venv from uv.lock
docker compose up -d          # Postgres + Qdrant
docker compose ps             # both should show "healthy"
uv run pytest                 # unit tests
uv run pytest -m integration  # needs the services running
```
