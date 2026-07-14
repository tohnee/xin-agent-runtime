# -*- coding: utf-8 -*-
"""Health and readiness endpoints.

Health: returns 200 if the process is alive.
Readiness: returns 200 only when all required dependencies (storage,
message_bus, workspace_manager) are healthy.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

health_router = APIRouter(tags=["ops"])


@health_router.get("/health")
async def health() -> dict[str, str]:
    """Liveness probe.

    Returns:
        `dict[str, str]`: ``{"status": "ok"}``.
    """
    return {"status": "ok"}


@health_router.get("/ready")
async def readiness(request: Request) -> JSONResponse:
    """Readiness probe - checks all dependencies.

    Args:
        request (`Request`): The incoming request.

    Returns:
        `JSONResponse`: 200 if ready, 503 otherwise.
    """
    checks: dict[str, bool] = {}

    # Storage check.
    storage = getattr(request.app.state, "storage", None)
    checks["storage"] = storage is not None

    # Message bus check.
    bus = getattr(request.app.state, "message_bus", None)
    checks["message_bus"] = bus is not None

    # Workspace manager check.
    ws = getattr(request.app.state, "workspace_manager", None)
    checks["workspace_manager"] = ws is not None

    all_ok = all(checks.values())
    status_code = 200 if all_ok else 503
    return JSONResponse(
        {"status": "ready" if all_ok else "not_ready", "checks": checks},
        status_code=status_code,
    )
