"""Integration tests for root and health-check API endpoints."""

from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.config import Settings, get_settings
from app.main import create_app


def test_root_endpoint_returns_service_metadata(client: TestClient) -> None:
    """Verify root endpoint provides service metadata and discovery links."""
    response = client.get("/")
    assert response.status_code == 200
    payload = response.json()
    assert payload["service"] == "Intelligent Digital Forensics System"
    assert payload["version"] == "0.1.0"
    assert payload["docs"] == "/docs"
    assert payload["health"] == "/api/v1/health"


def test_liveness_endpoint(client: TestClient) -> None:
    """Verify /api/v1/health/live reports alive."""
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "alive"
    assert payload["service"] == "Intelligent Digital Forensics System"
    assert "timestamp" in payload


def test_health_summary_when_database_is_up(client: TestClient) -> None:
    """Verify /api/v1/health reports healthy when database is reachable."""
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "healthy"
    assert payload["environment"] == "testing"
    assert payload["database"]["status"] == "up"
    assert payload["database"]["latency_ms"] is not None
    assert payload["database"]["error"] is None


def test_readiness_when_database_is_up(client: TestClient) -> None:
    """Verify /api/v1/health/ready returns HTTP 200 when database is reachable."""
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "ready"
    assert payload["database"]["status"] == "up"


def test_health_and_readiness_when_database_is_down() -> None:
    """Verify degraded health (200) and not_ready readiness (503) when DB is unreachable."""
    unreachable_settings = Settings(
        _env_file=None,
        ENVIRONMENT="testing",
        POSTGRES_HOST="127.0.0.1",
        POSTGRES_PORT=59998,
        POSTGRES_USER="forensics_user",
        POSTGRES_PASSWORD="secret",
        POSTGRES_DB="forensics_db",
        DB_POOL_TIMEOUT=1,
    )
    app = create_app(unreachable_settings)
    app.dependency_overrides[get_settings] = lambda: unreachable_settings

    # Use an invalid SQLite path (directory instead of file) to fail instantly without TCP wait
    broken_engine = create_engine("sqlite:////nonexistent_dir_for_test/broken.db")
    with TestClient(app) as test_client:
        app.state.db_engine.dispose()
        app.state.db_engine = broken_engine

        health_resp = test_client.get("/api/v1/health")
        assert health_resp.status_code == 200
        health_data = health_resp.json()
        assert health_data["status"] == "degraded"
        assert health_data["database"]["status"] == "down"
        assert health_data["database"]["error"] is not None

        ready_resp = test_client.get("/api/v1/health/ready")
        assert ready_resp.status_code == 503
        ready_data = ready_resp.json()
        assert ready_data["status"] == "not_ready"
        assert ready_data["database"]["status"] == "down"

    broken_engine.dispose()
    app.dependency_overrides.clear()
