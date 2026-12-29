"""Typed application settings, loaded from environment variables and .env."""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime configuration in one place.

    Values come from environment variables prefixed with CT_ (or a .env file).
    Secrets use SecretStr so they never appear in logs or reprs.
    """

    model_config = SettingsConfigDict(env_prefix="CT_", env_file=".env", extra="ignore")

    # PostgreSQL (system of record)
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "circulartrail"
    postgres_user: str = "circulartrail"
    postgres_password: SecretStr = SecretStr("circulartrail")

    # A complete address from a hosting service such as Neon. It replaces the five values above.
    postgres_url: SecretStr | None = None

    # Qdrant (vector store). Not "localhost": Windows tries IPv6 first, where Docker isn't
    # listening, and the client opens a new connection (and waits again) for every request.
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_path: str | None = None  # a folder instead of a server, see retrieval/client.py
    qdrant_collection_prefix: str = "ct_units"

    # Local embedding model (ONNX, runs on CPU, downloaded once). See ADR-009.
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_cache_dir: str = "models"  # git-ignored
    # Reads question and clause together and orders the best 20 hits again. See ADR-020.
    rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"

    # Says whether a clause contradicts a claim. See ADR-023.
    entailment_model: str = "Xenova/nli-deberta-v3-xsmall"

    # LLM access and cost guards. Paid calls stay disabled until explicitly approved.
    gemini_api_key: SecretStr | None = None
    allow_paid_llm_calls: bool = False
    max_usd_per_run: float = Field(default=0.0, ge=0.0)
    max_llm_calls_per_run: int = Field(default=200, ge=0)  # also on the free tier
    llm_model: str = "gemini-3.5-flash-lite"
    llm_cache_dir: str = "data/llm_cache"  # git-ignored

    # Web API. Only these names may appear in the address bar, see api/app.py.
    api_hosts: list[str] = ["localhost", "127.0.0.1"]
    api_questions_per_minute: int = Field(default=10, ge=1)
    # Login, see api/login.py. Without a hash there is no login, and the server then refuses to
    # listen to anything but this computer.
    api_password_hash: SecretStr | None = None
    api_https: bool = False  # true behind HTTPS: the browser then never sends the cookie without it
    api_behind_proxy: bool = False  # true on Cloud Run only, see api/visitor.py

    @property
    def database_url(self) -> str:
        """SQLAlchemy URL using the psycopg 3 driver."""
        if self.postgres_url and (given := self.postgres_url.get_secret_value().strip()):
            scheme, found, rest = given.partition("://")
            if not found or scheme not in ("postgresql", "postgres", "postgresql+psycopg"):
                raise ValueError("CT_POSTGRES_URL must start with postgresql://")
            return f"postgresql+psycopg://{rest}"
        password = self.postgres_password.get_secret_value()
        return (
            f"postgresql+psycopg://{self.postgres_user}:{password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


@lru_cache
def get_settings() -> Settings:
    """Return one cached Settings instance per process."""
    return Settings()
