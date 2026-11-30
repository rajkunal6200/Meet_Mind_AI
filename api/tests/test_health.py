"""
Tests for the health check endpoints.
"""

import pytest
from httpx import AsyncClient


class TestPingEndpoint:
    """Tests for the /ping liveness probe."""

    @pytest.mark.asyncio
    async def test_ping_returns_200(self, async_client: AsyncClient) -> None:
        response = await async_client.get("/api/v1/ping")
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_ping_response_body(self, async_client: AsyncClient) -> None:
        response = await async_client.get("/api/v1/ping")
        data = response.json()
        assert data["status"] == "ok"
        assert data["message"] == "pong"


class TestHealthEndpoint:
    """Tests for the /health readiness probe."""

    @pytest.mark.asyncio
    async def test_health_returns_200(self, async_client: AsyncClient) -> None:
        response = await async_client.get("/api/v1/health")
        # The endpoint always returns 200 (even when services are degraded)
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_health_response_schema(self, async_client: AsyncClient) -> None:
        response = await async_client.get("/api/v1/health")
        data = response.json()
        assert "status" in data
        assert data["status"] in ("healthy", "degraded", "unhealthy")
        assert "version" in data
        assert "environment" in data
        assert "services" in data

    @pytest.mark.asyncio
    async def test_health_contains_expected_services(self, async_client: AsyncClient) -> None:
        response = await async_client.get("/api/v1/health")
        data = response.json()
        services = data["services"]
        assert "database" in services
        assert "cache" in services

    @pytest.mark.asyncio
    async def test_health_service_status_values(self, async_client: AsyncClient) -> None:
        response = await async_client.get("/api/v1/health")
        data = response.json()
        valid_statuses = {"healthy", "unhealthy", "unknown"}
        for service_name, service_data in data["services"].items():
            assert service_data["status"] in valid_statuses, (
                f"Service '{service_name}' has unexpected status '{service_data['status']}'"
            )

    @pytest.mark.asyncio
    async def test_health_version_matches_settings(self, async_client: AsyncClient) -> None:
        from app.core.config import settings
        response = await async_client.get("/api/v1/health")
        data = response.json()
        assert data["version"] == settings.APP_VERSION
