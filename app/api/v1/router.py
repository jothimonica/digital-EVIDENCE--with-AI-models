"""Central API v1 router registration."""

from fastapi import APIRouter

from app.api.v1.endpoints import health
from app.evidence import routes as evidence_routes

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(evidence_routes.router)
