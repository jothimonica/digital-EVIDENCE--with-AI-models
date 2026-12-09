"""Shared pytest fixtures for unit and integration tests."""

from collections.abc import Generator
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.main import create_app
import app.models  # noqa: F401


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    """Provide isolated test settings backed by a temporary DB and staging dir."""
    db_file = tmp_path / "test_forensics.db"
    staging_dir = tmp_path / "staging"
    return Settings(
        ENVIRONMENT="testing",
        DEBUG=True,
        LOG_LEVEL="WARNING",
        DATABASE_URL=f"sqlite:///{db_file.as_posix()}",
        EVIDENCE_STAGING_DIR=str(staging_dir),
        MAX_UPLOAD_SIZE_BYTES=1024 * 1024,  # 1 MiB for fast size-limit tests
        UPLOAD_CHUNK_SIZE_BYTES=4096,
        DOCS_ENABLED=True,
    )


@pytest.fixture()
def client(test_settings: Settings) -> Generator[TestClient, None, None]:
    """Create a FastAPI TestClient with lifespan active and initialized tables."""
    app = create_app(test_settings)
    app.dependency_overrides[get_settings] = lambda: test_settings
    with TestClient(app) as test_client:
        Base.metadata.create_all(bind=app.state.db_engine)
        yield test_client
    app.dependency_overrides.clear()
