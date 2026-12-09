"""Unit tests for configuration management."""

from pydantic import ValidationError
import pytest

from app.core.config import Settings


def test_default_postgres_uri_construction() -> None:
    """Verify PostgreSQL psycopg URI is constructed from POSTGRES_* fields."""
    settings = Settings(
        _env_file=None,
        POSTGRES_HOST="db.internal",
        POSTGRES_PORT=5433,
        POSTGRES_USER="forensic_admin",
        POSTGRES_PASSWORD="p@ss:word/123",
        POSTGRES_DB="evidence_db",
    )
    assert (
        settings.sqlalchemy_database_uri
        == "postgresql+psycopg://forensic_admin:p%40ss%3Aword%2F123@db.internal:5433/evidence_db"
    )


def test_explicit_database_url_overrides_components() -> None:
    """Verify explicit DATABASE_URL takes precedence over POSTGRES_* components."""
    explicit_url = "postgresql+psycopg://custom:secret@localhost:5432/custom_db"
    settings = Settings(_env_file=None, DATABASE_URL=explicit_url)
    assert settings.sqlalchemy_database_uri == explicit_url


@pytest.mark.parametrize(
    ("raw_prefix", "expected"),
    [
        ("api/v1", "/api/v1"),
        ("/api/v1/", "/api/v1"),
        ("  /api/v2/  ", "/api/v2"),
        ("", "/api/v1"),
    ],
)
def test_api_prefix_normalization(raw_prefix: str, expected: str) -> None:
    """Verify API prefix is consistently normalized."""
    settings = Settings(_env_file=None, API_V1_PREFIX=raw_prefix)
    assert settings.API_V1_PREFIX == expected


def test_invalid_port_and_environment_raise_validation_error() -> None:
    """Verify invalid configuration values are rejected by Pydantic."""
    with pytest.raises(ValidationError):
        Settings(_env_file=None, POSTGRES_PORT=70000)

    with pytest.raises(ValidationError):
        Settings(_env_file=None, ENVIRONMENT="staging")  # type: ignore[arg-type]
