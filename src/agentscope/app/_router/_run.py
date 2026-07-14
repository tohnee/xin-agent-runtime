# -*- coding: utf-8 -*-
"""Run router - HTTP endpoints for querying run state.

Exposes:
- ``GET /runs/{run_id}`` - fetch a run record.
- ``GET /runs/{run_id}/steps`` - list steps for a run.
- ``GET /tenants/{tenant_id}/runs`` - list runs for a tenant.

The router depends on ``RunService`` being available on
``app.state.run_service`` (set by the lifespan).
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from .._service._run import RunService

run_router = APIRouter(prefix="/runs", tags=["runs"])


def _svc(request: Request) -> RunService:
    """Get the RunService from app state.

    Args:
        request (`Request`): The incoming request.

    Returns:
        `RunService`: The run service.

    Raises:
        `HTTPException`: 503 if the service is not configured.
    """
    svc: RunService | None = getattr(request.app.state, "run_service", None)
    if svc is None:
        raise HTTPException(
            status_code=503,
            detail="RunService is not configured on this server.",
        )
    return svc


@run_router.get("/{run_id}")
async def get_run(run_id: str, request: Request) -> dict[str, Any]:
    """Fetch a run record by id.

    Args:
        run_id (`str`): The run id.
        request (`Request`): The incoming request.

    Returns:
        `dict[str, Any]`: The serialized run record.

    Raises:
        `HTTPException`: 404 if the run is not found.
    """
    svc = _svc(request)
    run = await svc.get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return run.model_dump(mode="json")


@run_router.get("/{run_id}/steps")
async def list_run_steps(
    run_id: str,
    request: Request,
) -> list[dict[str, Any]]:
    """List all steps for a run.

    Args:
        run_id (`str`): The run id.
        request (`Request`): The incoming request.

    Returns:
        `list[dict[str, Any]]`: The serialized step records.
    """
    svc = _svc(request)
    steps = await svc.list_steps(run_id)
    return [s.model_dump(mode="json") for s in steps]
