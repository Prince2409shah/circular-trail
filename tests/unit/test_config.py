import os

import pytest
from pydantic import ValidationError

from circulartrail.config import Settings


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Isolate each test from CT_* variables set on the developer's machine."""

    for key in list(os.environ):
        if key.startswith("CT_"):
            monkeypatch.delenv(key)


def make_settings() -> Settings:
    return Settings(_env_file=None)


def test_defaults_build_psycopg_url() -> None:
    url = make_settings().database_url
    assert url.startswith("postgresql+psycopg://")
    assert "@localhost:5432/circulartrail" in url


def test_env_overrides_and_secret_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CT_POSTGRES_PASSWORD", "s3cret")
    monkeypatch.setenv("CT_POSTGRES_PORT", "6543")
    settings = make_settings()
    assert settings.postgres_port == 6543
    assert "s3cret" not in repr(settings)
    assert "s3cret" in settings.database_url


def test_paid_calls_disabled_by_default() -> None:
    settings = make_settings()
    assert settings.allow_paid_llm_calls is False
    assert settings.max_usd_per_run == 0.0


def test_negative_budget_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CT_MAX_USD_PER_RUN", "-1")
    with pytest.raises(ValidationError):
        make_settings()


def test_a_complete_address_replaces_the_parts(monkeypatch: pytest.MonkeyPatch) -> None:
    given = "postgresql://me:s3cret@db.example.test/neondb?sslmode=require"
    monkeypatch.setenv("CT_POSTGRES_URL", given)
    settings = make_settings()
    assert settings.database_url == given.replace("postgresql://", "postgresql+psycopg://")
    assert "s3cret" not in repr(settings)


def test_an_address_of_another_database_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CT_POSTGRES_URL", "mysql://me:s3cret@db.example.test/x")
    with pytest.raises(ValueError, match="must start with") as e:
        _ = make_settings().database_url
    assert "s3cret" not in str(e.value)
