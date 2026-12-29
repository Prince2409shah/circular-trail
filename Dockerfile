# The app: the web page, the API and the setup commands. Two versions, see docs/DEPLOYMENT.md:
#   server   for our own computer with Docker Compose, next to PostgreSQL and Qdrant
#   cloud    for Cloud Run: the models and the search index are inside (the last one, so the default)
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN NEXT_TELEMETRY_DISABLED=1 npm run build

FROM python:3.12-slim AS server
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_CACHE=1 UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 PATH=/app/.venv/bin:$PATH
RUN pip install --no-cache-dir --root-user-action=ignore "uv==0.11.*"
# First only the libraries: this layer is built again only when the lock file changes.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src/ src/
RUN uv sync --locked --no-dev
COPY alembic.ini ./
COPY migrations/ migrations/
COPY corpus/ corpus/
COPY evaluation/ evaluation/
COPY data/raw/ data/raw/
COPY --from=web /web/out web/out
# Not root: whoever breaks into the app owns only its two data folders. It needs a home folder,
# because the library that downloads the models writes there.
RUN useradd --uid 10001 --create-home app && mkdir -p models data/interim data/llm_cache && chown -R app models data
USER app
EXPOSE 8000
CMD ["python", "-m", "circulartrail.api", "--host", "0.0.0.0"]

FROM server AS cloud
# Inside the image, because a container on Cloud Run starts empty each time.
RUN python -c "from circulartrail.config import Settings; \
from circulartrail.retrieval.embed import FastEmbedder; \
from circulartrail.retrieval.rerank import FastReranker; \
from circulartrail.verify.entailment import OnnxEntailment; \
s = Settings(); d = s.embedding_cache_dir; \
FastEmbedder(s.embedding_model, d); FastReranker(s.rerank_model, d); \
OnnxEntailment(s.entailment_model, d)" && rm -rf ~/.cache
# Made on the laptop by deploy/pack.py. The app opens it with a lock file, so it must own it.
COPY --chown=app data/index/ data/index/
ENV HF_HUB_OFFLINE=1 CT_QDRANT_PATH=data/index
