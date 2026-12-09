"""Unit tests for SQLAlchemy engine creation, session lifecycle, and DB health."""

from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import Base, NAMING_CONVENTION
from app.db.session import (
    check_database_health,
    create_db_engine,
    create_session_factory,
    get_db,
)


def test_declarative_base_has_deterministic_naming_convention() -> None:
    """Ensure Base metadata includes standard forensic constraint naming rules."""
    assert Base.metadata.naming_convention == NAMING_CONVENTION


def test_postgres_engine_pool_configuration() -> None:
    """Ensure PostgreSQL engine applies configured pool parameters without connecting."""
    settings = Settings(
        _env_file=None,
        POSTGRES_HOST="localhost",
        POSTGRES_PORT=5432,
        POSTGRES_USER="forensics_user",
        POSTGRES_PASSWORD="secret",
        POSTGRES_DB="forensics_db",
        DB_POOL_SIZE=7,
        DB_MAX_OVERFLOW=14,
        DB_POOL_TIMEOUT=45,
    )
    db_engine = create_db_engine(settings)
    try:
        assert db_engine.dialect.name == "postgresql"
        assert db_engine.pool.size() == 7
        assert db_engine.pool._max_overflow == 14
        assert db_engine.pool._timeout == 45
    finally:
        db_engine.dispose()


def test_check_database_health_success(tmp_path: Path) -> None:
    """Verify check_database_health succeeds on a reachable database."""
    db_file = tmp_path / "healthy.db"
    settings = Settings(_env_file=None, DATABASE_URL=f"sqlite:///{db_file.as_posix()}")
    db_engine = create_db_engine(settings)
    try:
        result = check_database_health(db_engine)
        assert result.connected is True
        assert result.dialect == "sqlite"
        assert result.latency_ms is not None and result.latency_ms >= 0
        assert result.error is None
    finally:
        db_engine.dispose()


def test_check_database_health_failure_does_not_leak_credentials() -> None:
    """Verify unreachable database returns structured error without credential leaks."""
    secret_password = "SuperSecretForensicPassword999"
    settings = Settings(
        _env_file=None,
        POSTGRES_HOST="127.0.0.1",
        POSTGRES_PORT=59999,
        POSTGRES_USER="forensics_user",
        POSTGRES_PASSWORD=secret_password,
        POSTGRES_DB="forensics_db",
        DB_POOL_TIMEOUT=1,
        DB_CONNECT_TIMEOUT=1,
    )
    db_engine = create_db_engine(settings)
    try:
        result = check_database_health(db_engine)
        assert result.connected is False
        assert result.dialect == "postgresql"
        assert result.error is not None
        assert secret_password not in result.error
    finally:
        db_engine.dispose()


def test_get_db_dependency_yields_working_session(tmp_path: Path) -> None:
    """Verify get_db yields an active SQLAlchemy Session bound to app.state."""
    db_file = tmp_path / "session.db"
    settings = Settings(_env_file=None, DATABASE_URL=f"sqlite:///{db_file.as_posix()}")
    db_engine = create_db_engine(settings)
    mini_app = FastAPI()
    mini_app.state.db_engine = db_engine
    mini_app.state.session_factory = create_session_factory(db_engine)

    @mini_app.get("/ping-db")
    def ping_db(db: Session = Depends(get_db)) -> dict[str, int]:
        value = db.execute(text("SELECT 1")).scalar_one()
        return {"value": int(value)}

    try:
        with TestClient(mini_app) as test_client:
            response = test_client.get("/ping-db")
            assert response.status_code == 200
            assert response.json() == {"value": 1}
    finally:
        db_engine.dispose()
