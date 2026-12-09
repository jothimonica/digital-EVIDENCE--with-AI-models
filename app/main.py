"""FastAPI application factory, lifespan hooks, middleware, and Swagger setup."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.db.session import (
    check_database_health,
    create_db_engine,
    create_session_factory,
)
from app.evidence.validators import EvidenceError

logger = logging.getLogger(__name__)

OPENAPI_TAGS_METADATA = [
    {
        "name": "Health",
        "description": "Service liveness, readiness, and PostgreSQL connectivity diagnostics.",
    },
    {
        "name": "Evidence",
        "description": "Phase 2 digital evidence ingestion, validation, staging, and metadata lookup.",
    },
]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Initialize database engine on startup and cleanly dispose on shutdown."""
    settings: Settings = app.state.settings
    db_engine = create_db_engine(settings)
    app.state.db_engine = db_engine
    app.state.session_factory = create_session_factory(db_engine)

    db_status = check_database_health(db_engine)
    if db_status.connected:
        logger.info(
            "Database connection verified (dialect=%s, latency_ms=%s)",
            db_status.dialect,
            db_status.latency_ms,
        )
    else:
        logger.warning(
            "Database unavailable at startup (%s): %s",
            db_status.dialect,
            db_status.error,
        )

    try:
        yield
    finally:
        db_engine.dispose()
        logger.info("Database engine disposed cleanly.")


def _register_exception_handlers(app: FastAPI) -> None:
    """Register consistent JSON exception handlers across the API."""

    @app.exception_handler(EvidenceError)
    async def evidence_exception_handler(
        request: Request, exc: EvidenceError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": exc.error_code,
                "message": exc.message,
                "path": str(request.url.path),
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "error": "validation_error",
                "message": "Request validation failed.",
                "details": exc.errors(),
                "path": str(request.url.path),
            },
        )

    @app.exception_handler(status.HTTP_500_INTERNAL_SERVER_ERROR)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        logger.exception("Unhandled server exception at %s", request.url.path)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": "internal_server_error",
                "message": "An unexpected internal error occurred.",
                "path": str(request.url.path),
            },
        )


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.LOG_LEVEL)

    docs_url = "/docs" if resolved_settings.DOCS_ENABLED else None
    redoc_url = "/redoc" if resolved_settings.DOCS_ENABLED else None
    openapi_url = "/openapi.json" if resolved_settings.DOCS_ENABLED else None

    application = FastAPI(
        title=resolved_settings.APP_NAME,
        version=resolved_settings.APP_VERSION,
        description=resolved_settings.APP_DESCRIPTION,
        debug=resolved_settings.DEBUG,
        docs_url=docs_url,
        redoc_url=redoc_url,
        openapi_url=openapi_url,
        openapi_tags=OPENAPI_TAGS_METADATA,
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    _register_exception_handlers(application)
    application.include_router(api_router, prefix=resolved_settings.API_V1_PREFIX)

    @application.get("/", include_in_schema=False)
    def root() -> dict[str, str | None]:
        """Provide basic service pointer and documentation URLs."""
        return {
            "service": resolved_settings.APP_NAME,
            "version": resolved_settings.APP_VERSION,
            "docs": docs_url,
            "health": f"{resolved_settings.API_V1_PREFIX}/health",
        }

    return application


app = create_app()
