"""
Pydantic schemas for the health check endpoints.
"""

from typing import Literal

from pydantic import BaseModel


class ServiceStatus(BaseModel):
    status: Literal["healthy", "unhealthy", "unknown"] = "unknown"
    message: str = ""


class HealthResponse(BaseModel):
    status: Literal["healthy", "degraded", "unhealthy"]
    version: str
    environment: str
    services: dict[str, ServiceStatus]

    model_config = {"json_schema_extra": {
        "example": {
            "status": "healthy",
            "version": "0.1.0",
            "environment": "development",
            "services": {
                "database": {"status": "healthy", "message": "PostgreSQL connection is operational"},
                "cache": {"status": "healthy", "message": "Redis connection is operational"},
            },
        }
    }}
