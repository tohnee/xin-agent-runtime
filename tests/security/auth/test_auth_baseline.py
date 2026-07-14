# -*- coding: utf-8 -*-
"""Phase 0 baseline: AuthMiddleware fails closed.

When the middleware is mounted but no API keys / JWT parser / API key
store are configured, every non-public route must reject with 401
rather than passing requests through unauthenticated.
"""
import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from xruntime._gateway._auth import AuthMiddleware


def _build_app(api_keys=None, api_key_store=None, jwt_parser=None):
    """Build a minimal Starlette app with AuthMiddleware mounted."""

    async def _protected(request):
        return JSONResponse({"ok": True})

    async def _health(request):
        return JSONResponse({"ok": True})

    app = Starlette(
        routes=[
            Route("/v1/messages", _protected, methods=["POST"]),
            Route("/health", _health, methods=["GET"]),
        ],
    )
    app.add_middleware(
        AuthMiddleware,
        api_keys=api_keys,
        api_key_store=api_key_store,
        jwt_parser=jwt_parser,
    )
    return app


class TestAuthBaseline:
    """Auth middleware fails closed without keys."""

    @pytest.mark.asyncio
    async def test_auth_middleware_fails_closed_without_keys(self):
        """No configured keys -> every non-public route returns 401."""
        from httpx import ASGITransport, AsyncClient

        app = _build_app(api_keys=None)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://t") as c:
            resp = await c.post("/v1/messages", json={})
            assert resp.status_code == 401

    @pytest.mark.asyncio
    async def test_auth_middleware_allows_public_routes(self):
        """Public routes (e.g. /health) bypass auth."""
        from httpx import ASGITransport, AsyncClient

        app = _build_app(api_keys=None)
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://t") as c:
            resp = await c.get("/health")
            assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_auth_middleware_accepts_valid_key(self):
        """A valid API key is accepted."""
        from httpx import ASGITransport, AsyncClient

        app = _build_app(api_keys={"valid-key"})
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://t") as c:
            resp = await c.post(
                "/v1/messages",
                json={},
                headers={"x-api-key": "valid-key"},
            )
            assert resp.status_code == 200

    @pytest.mark.asyncio
    async def test_auth_middleware_rejects_invalid_key(self):
        """An invalid API key is rejected with 401."""
        from httpx import ASGITransport, AsyncClient

        app = _build_app(api_keys={"valid-key"})
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://t") as c:
            resp = await c.post(
                "/v1/messages",
                json={},
                headers={"x-api-key": "wrong-key"},
            )
            assert resp.status_code == 401
