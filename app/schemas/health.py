"""Pydantic response schemas for health and readiness endpoints."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class DatabaseHealth(BaseModel):
    """Database connectivity diagnostic details."""

    status: Literal["up", "down"]
    dialect: str = Field(..., examples=["postgresql"])
    latency_ms: float | None = Field(default=None, examples=[1.42])
    error: str | None = Field(default=None, examples=[None])


class HealthCheckResponse(BaseModel):
    """Overall service and dependency health summary."""

    status: Literal["healthy", "degraded"]
    service: str
    version: str
    environment: str
    timestamp: datetime
    database: DatabaseHealth


class LivenessResponse(BaseModel):
    """Lightweight process liveness response."""

    status: Literal["alive"]
    service: str
    version: str
    timestamp: datetime


class ReadinessResponse(BaseModel):
    """Readiness probe response indicating whether critical dependencies are up."""

    status: Literal["ready", "not_ready"]
    service: str
    version: str
    timestamp: datetime
    database: DatabaseHealth
