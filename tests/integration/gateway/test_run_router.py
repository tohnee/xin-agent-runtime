# -*- coding: utf-8 -*-
"""Phase 1 TDD: Run router HTTP endpoints.

Tests the ``GET /runs/{run_id}`` and ``GET /runs/{run_id}/steps``
endpoints using a fakeredis-backed RunService.
"""
import pytest
import fakeredis.aioredis
from httpx import ASGITransport, AsyncClient
from fastapi import FastAPI

from agentscope.app.storage import RedisStorage
from agentscope.app._service._run import RunService
from agentscope.app._router._run import run_router
from agentscope.app.storage._model import StepType


def _make_storage(fr: fakeredis.aioredis.FakeRedis) -> RedisStorage:
    """Build a fakeredis-backed RedisStorage."""

    class _S(RedisStorage):
        async def __aenter__(self) -> "_S":  # type: ignore[override]
            self._client = fr
            return self

        async def aclose(self) -> None:
            self._client = None

    return _S()


class TestRunRouter:
    """Run router endpoints."""

    @pytest.mark.asyncio
    async def test_get_run_returns_record(self) -> None:
        """GET /runs/{id} should return the run record."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            svc = RunService(storage)
            run = await svc.create_run(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
            )

            app = FastAPI()
            app.state.run_service = svc
            app.include_router(run_router)

            transport = ASGITransport(app=app)
            async with AsyncClient(
                transport=transport,
                base_url="http://t",
            ) as client:
                resp = await client.get(f"/runs/{run.id}")
                assert resp.status_code == 200
                data = resp.json()
                assert data["id"] == run.id
                assert data["tenant_id"] == "t1"
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_get_run_404_for_missing(self) -> None:
        """GET /runs/{id} should 404 for a missing run."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            svc = RunService(storage)
            app = FastAPI()
            app.state.run_service = svc
            app.include_router(run_router)

            transport = ASGITransport(app=app)
            async with AsyncClient(
                transport=transport,
                base_url="http://t",
            ) as client:
                resp = await client.get("/runs/nonexistent")
                assert resp.status_code == 404
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_list_steps_returns_empty(self) -> None:
        """GET /runs/{id}/steps should return an empty list initially."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            svc = RunService(storage)
            run = await svc.create_run(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
            )

            app = FastAPI()
            app.state.run_service = svc
            app.include_router(run_router)

            transport = ASGITransport(app=app)
            async with AsyncClient(
                transport=transport,
                base_url="http://t",
            ) as client:
                resp = await client.get(f"/runs/{run.id}/steps")
                assert resp.status_code == 200
                assert resp.json() == []
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_list_steps_returns_steps(self) -> None:
        """GET /runs/{id}/steps should return recorded steps."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            svc = RunService(storage)
            run = await svc.create_run(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
            )
            await svc.record_step(run.id, StepType.MODEL_CALL)
            await svc.record_step(run.id, StepType.TOOL_CALL)

            app = FastAPI()
            app.state.run_service = svc
            app.include_router(run_router)

            transport = ASGITransport(app=app)
            async with AsyncClient(
                transport=transport,
                base_url="http://t",
            ) as client:
                resp = await client.get(f"/runs/{run.id}/steps")
                assert resp.status_code == 200
                steps = resp.json()
                assert len(steps) == 2
                assert steps[0]["type"] == "model_call"
                assert steps[1]["type"] == "tool_call"
        await fr.aclose()
