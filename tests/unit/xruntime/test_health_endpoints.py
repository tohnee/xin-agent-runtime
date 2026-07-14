# -*- coding: utf-8 -*-
"""Phase 8 TDD: Health and readiness endpoints."""
import pytest
from httpx import ASGITransport, AsyncClient
from fastapi import FastAPI

from xruntime._runtime._ops import health_router


def _build_app(with_state: bool = True) -> FastAPI:
    """Build a minimal app with health routes."""
    app = FastAPI()
    app.include_router(health_router)
    if with_state:
        app.state.storage = object()
        app.state.message_bus = object()
        app.state.workspace_manager = object()
    return app


class TestHealthEndpoints:
    """Health and readiness probes."""

    @pytest.mark.asyncio
    async def test_health_returns_ok(self) -> None:
        """GET /health should return 200."""
        app = _build_app()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://t") as c:
            resp = await c.get("/health")
            assert resp.status_code == 200
            assert resp.json()["status"] == "ok"

    @pytest.mark.asyncio
    async def test_ready_when_all_deps_present(self) -> None:
        """GET /ready should return 200 when all deps are set."""
        app = _build_app(with_state=True)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://t") as c:
            resp = await c.get("/ready")
            assert resp.status_code == 200
            checks = resp.json()["checks"]
            assert checks["storage"] is True
            assert checks["message_bus"] is True
            assert checks["workspace_manager"] is True

    @pytest.mark.asyncio
    async def test_not_ready_when_storage_missing(self) -> None:
        """GET /ready should return 503 when storage is missing."""
        app = _build_app(with_state=False)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://t") as c:
            resp = await c.get("/ready")
            assert resp.status_code == 503
            assert resp.json()["status"] == "not_ready"

    @pytest.mark.asyncio
    async def test_not_ready_when_bus_missing(self) -> None:
        """GET /ready should return 503 when message_bus is missing."""
        app = _build_app(with_state=True)
        app.state.message_bus = None
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://t") as c:
            resp = await c.get("/ready")
            assert resp.status_code == 503
