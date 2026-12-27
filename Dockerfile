# The app for a server: the web page, the API and the two setup commands. See docs/DEPLOYMENT.md.
FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN NEXT_TELEMETRY_DISABLED=1 npm run build

FROM python:3.12-slim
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
# Not root: whoever breaks into the app owns only its two data folders.
RUN useradd --uid 10001 app && mkdir -p models data/interim data/llm_cache && chown -R app models data
USER app
EXPOSE 8000
CMD ["python", "-m", "circulartrail.api", "--host", "0.0.0.0"]
