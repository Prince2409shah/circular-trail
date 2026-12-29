# CircularTrail

Ask a question about RBI's KYC rules and get the answer that was right **on a given day**, with the
exact clause, its dates and a word-for-word quote.
An informational research tool, not legal advice.

| Question: what share makes someone the beneficial owner of a company? | Answer |
|---|---|
| On 1 June 2020 | More than 25 percent (2016 Direction, clause 3(a)(iv)(a)(1)) |
| Today | More than 10 percent (2025 Directions, clause 5(1)(iv)(a)) |

RBI changes single paragraphs through later circulars. A search over all these texts returns old and
new wordings side by side, and a language model cannot tell which one counts. CircularTrail stores
every wording with the days on which it was in force, and only searches the ones that count.

## How it works

```mermaid
flowchart LR
  Q[Question and date] --> S[Search the wordings in force: BM25 + embeddings + reranker]
  S --> L[Follow links between clauses]
  L --> G[Gemini writes claims with quotes]
  G --> C[Code checks quote, number and date]
  C --> A[Answer with clauses, or a refusal]
  P[(PostgreSQL: clause versions)] --> S
  P --> L
```

## Results

**Final test:** 150 questions that were never used to improve the system. It ran once.

| Measure | Result | 95% range |
|---|---|---|
| Right answers | 92 of 110 (84%) | 76% to 89% |
| Refused when the rules have no answer | 39 of 40 | 87% to 99.6% |
| Answers with an outdated fact | 0 | |
| First search result is outdated | 0% (61% without the date filter) | |

A language model drafted the questions and answer keys, and one person checked them with its help. Of the
18 wrong answers, 11 are refusals, and in 12 the search did not find the right clause.

On the 100 development questions, 82 answers were right with dates and 70 without. The final test
without dates is not finished yet. All experiments, also those that did not help, are in
`docs/EXPERIMENT_LOG.md`. A five-minute tour is in `docs/DEMO.md`.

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
this computer only. To put it on the internet behind a login, follow `docs/DEPLOYMENT.md`.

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
