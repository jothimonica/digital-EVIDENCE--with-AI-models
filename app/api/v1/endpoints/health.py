"""Health-check and readiness endpoints for the Digital Forensics API."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request, Response, status

from app.core.config import Settings, get_settings
from app.db.session import check_database_health, create_db_engine
from app.schemas.health import (
    DatabaseHealth,
    HealthCheckResponse,
    LivenessResponse,
    ReadinessResponse,
)

router = APIRouter(prefix="/health", tags=["Health"])


def _get_database_health(request: Request, settings: Settings) -> DatabaseHealth:
    """Resolve app-bound engine and run a live database connectivity check."""
    db_engine = getattr(request.app.state, "db_engine", None)
    if db_engine is None:
        db_engine = create_db_engine(settings)
        request.app.state.db_engine = db_engine

    result = check_database_health(db_engine)
    return DatabaseHealth(
        status="up" if result.connected else "down",
        dialect=result.dialect,
        latency_ms=result.latency_ms,
        error=result.error,
    )


@router.get(
    "",
    response_model=HealthCheckResponse,
    status_code=status.HTTP_200_OK,
    summary="Service health summary",
    description=(
        "Returns overall application metadata and live database connectivity status. "
        "Returns status='degraded' if PostgreSQL is unreachable."
    ),
)
def health_check(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> HealthCheckResponse:
    """Return service and database health status."""
    db_health = _get_database_health(request, settings)
    overall_status = "healthy" if db_health.status == "up" else "degraded"
    return HealthCheckResponse(
        status=overall_status,
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
        timestamp=datetime.now(UTC),
        database=db_health,
    )


@router.get(
    "/live",
    response_model=LivenessResponse,
    status_code=status.HTTP_200_OK,
    summary="Liveness probe",
    description="Confirms the FastAPI process is running and able to handle requests.",
)
def liveness_probe(
    settings: Settings = Depends(get_settings),
) -> LivenessResponse:
    """Lightweight liveness check without external dependency calls."""
    return LivenessResponse(
        status="alive",
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        timestamp=datetime.now(UTC),
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    status_code=status.HTTP_200_OK,
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ReadinessResponse,
            "description": "Database dependency is unavailable.",
        }
    },
    summary="Readiness probe",
    description=(
        "Verifies PostgreSQL connectivity using SELECT 1. "
        "Returns HTTP 200 when ready, or HTTP 503 when the database is unavailable."
    ),
)
def readiness_probe(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> ReadinessResponse:
    """Verify critical dependencies before accepting forensic traffic."""
    db_health = _get_database_health(request, settings)
    is_ready = db_health.status == "up"
    if not is_ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status="ready" if is_ready else "not_ready",
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
        timestamp=datetime.now(UTC),
        database=db_health,
    )
