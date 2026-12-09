"""SQLAlchemy engine creation, session factory, and health verification."""

from collections.abc import Generator
from dataclasses import dataclass
import logging
import time

from fastapi import Request
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DatabaseHealthResult:
    """Result of a database connectivity check."""

    connected: bool
    dialect: str
    latency_ms: float | None = None
    error: str | None = None


def create_db_engine(settings: Settings | None = None) -> Engine:
    """Create a configured SQLAlchemy Engine for PostgreSQL or a test URI."""
    resolved = settings or get_settings()
    uri = resolved.sqlalchemy_database_uri
    engine_kwargs: dict[str, object] = {
        "echo": resolved.DB_ECHO,
        "pool_pre_ping": True,
    }

    if uri.startswith("sqlite"):
        engine_kwargs["connect_args"] = {"check_same_thread": False}
    else:
        engine_kwargs["pool_size"] = resolved.DB_POOL_SIZE
        engine_kwargs["max_overflow"] = resolved.DB_MAX_OVERFLOW
        engine_kwargs["pool_timeout"] = resolved.DB_POOL_TIMEOUT
        engine_kwargs["connect_args"] = {
            "connect_timeout": resolved.DB_CONNECT_TIMEOUT
        }

    return create_engine(uri, **engine_kwargs)


def create_session_factory(db_engine: Engine) -> sessionmaker[Session]:
    """Create a SQLAlchemy sessionmaker bound to the supplied engine."""
    return sessionmaker(
        bind=db_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )


def get_db(request: Request) -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy Session."""
    session_factory: sessionmaker[Session] | None = getattr(
        request.app.state, "session_factory", None
    )
    if session_factory is None:
        db_engine = create_db_engine()
        session_factory = create_session_factory(db_engine)
        request.app.state.db_engine = db_engine
        request.app.state.session_factory = session_factory

    db = session_factory()
    try:
        yield db
    finally:
        db.close()


def check_database_health(db_engine: Engine) -> DatabaseHealthResult:
    """Verify database connectivity by executing a lightweight SELECT 1 query."""
    start = time.perf_counter()
    dialect = db_engine.dialect.name
    try:
        with db_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return DatabaseHealthResult(
            connected=True,
            dialect=dialect,
            latency_ms=latency_ms,
        )
    except SQLAlchemyError as exc:
        logger.warning("Database health check failed (%s): %s", dialect, exc.__class__.__name__)
        return DatabaseHealthResult(
            connected=False,
            dialect=dialect,
            error=f"Database connection failed ({exc.__class__.__name__})",
        )
