# CircularTrail

Time-aware regulatory RAG over RBI circulars and Master Directions.
An informational research tool, not legal advice.

## Local setup (Windows, PowerShell)

Needs [uv](https://docs.astral.sh/uv/) and Docker Desktop (running).

```powershell
Copy-Item .env.example .env   # then edit values
uv sync                       # creates .venv from uv.lock
docker compose up -d          # Postgres + Qdrant
docker compose ps             # both should show "healthy"
uv run pytest                 # unit tests
uv run pytest -m integration  # needs the services running
```

With the values from `.env.example`, Postgres listens on `127.0.0.1:5433` (not the usual 5432,
so it does not clash with a PostgreSQL installed directly on Windows). Qdrant is on
`127.0.0.1:6333`.

## Search

```powershell
uv run python -m circulartrail.ingestion.cli ingest   # load the saved RBI pages into Postgres
uv run python -m circulartrail.retrieval.cli index    # build the search index in Qdrant
uv run python -m circulartrail.retrieval.cli search "How long are records kept?" --as-of 2024-06-01
uv run python -m circulartrail.retrieval.cli eval     # rebuild the index and measure every setup
```

The first run downloads the embedding model (about 70 MB) and the reranker (about 90 MB) into
`models/`, and the first answer downloads the claim checker (about 90 MB). They run on the CPU and
cost nothing.

## Web page

Needs [Node.js](https://nodejs.org) 22 or newer, only to build the page.

```powershell
cd web; npm install; npm run build; cd ..   # once, and after a change in web/
uv run python -m circulartrail.api          # then open http://localhost:8000
```

The interactive list of all endpoints is on `http://localhost:8000/docs`. The server listens on
this computer only and has no login, so do not open it to a network.

## Language model

Put a free Gemini key into `.env` as `CT_GEMINI_API_KEY`, from a Google project **without billing**.
Paid calls stay off unless `CT_ALLOW_PAID_LLM_CALLS=true`.

```powershell
uv run python -m circulartrail.llm.cli   # one tiny call, to check the key
uv run python -m circulartrail.answering.cli ask "What share made someone a controlling owner in 2020?"
uv run python -m circulartrail.answering.cli eval   # measure answers on the dev questions
uv run python -m circulartrail.graph.cli trail rbi-nbfc-kyc-2025 "63(9)"   # who changed a clause
uv run python -m circulartrail.graph.cli compare rbi-md-kyc-2016 "13(b)" 2020-01-01 2024-01-01
```

Every claim comes with its clause, the dates it was in force and an exact quote. Claims that fail
the checks are removed, and without a proven claim there is no answer. On the free tier, Google may
use your questions to improve its products, so do not ask about real customers.
