"""Integration tests for Swagger UI, ReDoc, and OpenAPI schema generation."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_swagger_and_redoc_endpoints_are_served(client: TestClient) -> None:
    """Verify Swagger UI and ReDoc pages are accessible when DOCS_ENABLED=true."""
    swagger_resp = client.get("/docs")
    assert swagger_resp.status_code == 200
    assert "SwaggerUIBundle" in swagger_resp.text

    redoc_resp = client.get("/redoc")
    assert redoc_resp.status_code == 200
    assert "redoc" in redoc_resp.text.lower()


def test_openapi_schema_contains_health_endpoints(client: TestClient) -> None:
    """Verify OpenAPI JSON includes configured metadata and Phase 1 health routes."""
    openapi_resp = client.get("/openapi.json")
    assert openapi_resp.status_code == 200
    schema = openapi_resp.json()

    assert schema["info"]["title"] == "Intelligent Digital Forensics System"
    assert schema["info"]["version"] == "0.1.0"
    assert "/api/v1/health" in schema["paths"]
    assert "/api/v1/health/live" in schema["paths"]
    assert "/api/v1/health/ready" in schema["paths"]
    assert "/api/v1/evidence/upload" in schema["paths"]
    assert "/api/v1/evidence/{evidence_id}" in schema["paths"]
    assert "/api/v1/evidence" in schema["paths"]

    tag_names = {tag["name"] for tag in schema.get("tags", [])}
    assert "Health" in tag_names
    assert "Evidence" in tag_names


def test_docs_can_be_disabled_via_configuration(tmp_path: Path) -> None:
    """Verify setting DOCS_ENABLED=false disables Swagger, ReDoc, and OpenAPI routes."""
    db_file = tmp_path / "no_docs.db"
    no_docs_settings = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        DOCS_ENABLED=False,
        DATABASE_URL=f"sqlite:///{db_file.as_posix()}",
    )
    app = create_app(no_docs_settings)
    with TestClient(app) as test_client:
        assert test_client.get("/docs").status_code == 404
        assert test_client.get("/redoc").status_code == 404
        assert test_client.get("/openapi.json").status_code == 404
