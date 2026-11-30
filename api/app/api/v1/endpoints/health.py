"""
Health check API endpoints.
"""

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.redis import check_redis_connection
from app.db.session import check_db_connection, get_db
from app.schemas.health import HealthResponse, ServiceStatus

router = APIRouter()


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Application Health Check",
    description=(
        "Returns the operational status of the API and its downstream dependencies "
        "(PostgreSQL, Redis). Used by load balancers and monitoring systems."
    ),
    tags=["Health"],
)
async def health_check(db: AsyncSession = Depends(get_db)) -> HealthResponse:
    """
    Perform a comprehensive health check of all services.

    Returns 200 OK when all services are healthy.
    Returns 200 OK with degraded status per service when one or more are unhealthy
    (the orchestration layer decides whether to mark the pod unhealthy).
    """
    db_ok = await check_db_connection()
    redis_ok = await check_redis_connection()

    services = {
        "database": ServiceStatus(
            status="healthy" if db_ok else "unhealthy",
            message="PostgreSQL connection is operational" if db_ok else "Cannot reach PostgreSQL",
        ),
        "cache": ServiceStatus(
            status="healthy" if redis_ok else "unhealthy",
            message="Redis connection is operational" if redis_ok else "Cannot reach Redis",
        ),
    }

    overall = "healthy" if all(s.status == "healthy" for s in services.values()) else "degraded"

    return HealthResponse(
        status=overall,
        version=settings.APP_VERSION,
        environment=settings.ENVIRONMENT,
        services=services,
    )


@router.get(
    "/ping",
    summary="Liveness Probe",
    description="Lightweight liveness probe — confirms the process is alive.",
    tags=["Health"],
)
async def ping() -> dict[str, str]:
    """Kubernetes / Docker liveness probe. Does not check dependencies."""
    return {"status": "ok", "message": "pong"}
