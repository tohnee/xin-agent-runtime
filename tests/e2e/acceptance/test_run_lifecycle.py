# -*- coding: utf-8 -*-
"""Phase 1 acceptance: run lifecycle.

Verifies the production behavior that every execution has a run id,
status transitions are observable, and step records are queryable.

These tests exercise the RunService directly (the same service the
gateway will use) to verify the governance contract without requiring
a full HTTP round-trip.
"""
from datetime import datetime

import pytest
import fakeredis.aioredis

from agentscope.app.storage import RedisStorage
from agentscope.app._service._run import RunService
from agentscope.app.storage._model import RunStatus, StepType


pytestmark = [pytest.mark.acceptance, pytest.mark.asyncio]


def _make_storage(fr: fakeredis.aioredis.FakeRedis) -> RedisStorage:
    """Build a fakeredis-backed RedisStorage."""

    class _S(RedisStorage):
        async def __aenter__(self) -> "_S":  # type: ignore[override]
            self._client = fr
            return self

        async def aclose(self) -> None:
            self._client = None

    return _S()


class TestRunLifecycleAcceptance:
    """A run can succeed, fail, cancel, and be queried."""

    async def test_run_succeeds_and_is_queryable(self) -> None:
        """A run should transition to succeeded and be queryable."""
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
            await svc.mark_running(run.id)
            await svc.record_step(run.id, StepType.MODEL_CALL)
            await svc.mark_succeeded(run.id)

            fetched = await svc.get_run(run.id)
            assert fetched is not None
            assert fetched.status == RunStatus.SUCCEEDED
            assert fetched.ended_at is not None

            steps = await svc.list_steps(run.id)
            assert len(steps) == 1
            assert steps[0].type == StepType.MODEL_CALL
        await fr.aclose()

    async def test_run_failure_is_queryable(self) -> None:
        """A failed run should carry a structured error."""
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
            await svc.mark_running(run.id)
            step = await svc.record_step(run.id, StepType.MODEL_CALL)
            await svc.mark_failed(
                run.id,
                code="MODEL_TIMEOUT",
                message="provider timed out",
                failed_step_id=step.id,
            )

            fetched = await svc.get_run(run.id)
            assert fetched is not None
            assert fetched.status == RunStatus.FAILED
            assert fetched.error is not None
            assert fetched.error.code == "MODEL_TIMEOUT"
            assert fetched.error.message == "provider timed out"
            assert fetched.error.failed_step_id == step.id
        await fr.aclose()

    async def test_run_cancellation(self) -> None:
        """A run should be cancellable."""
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
            await svc.mark_running(run.id)
            await svc.mark_cancelled(run.id)

            fetched = await svc.get_run(run.id)
            assert fetched is not None
            assert fetched.status == RunStatus.CANCELLED
            assert fetched.ended_at is not None
        await fr.aclose()

    async def test_run_idempotency_creates_one_run(self) -> None:
        """Same idempotency key should create exactly one run."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            svc = RunService(storage)
            run1 = await svc.create_run(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
                idempotency_key="idem-accept-1",
            )
            run2 = await svc.create_run(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
                idempotency_key="idem-accept-1",
            )
            assert run1.id == run2.id
            # Only one run in storage.
            runs = await storage.list_runs("t1")
            assert len(runs) == 1
        await fr.aclose()

    async def test_run_terminal_state_is_immutable(self) -> None:
        """A terminal run cannot transition to another status."""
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
            await svc.mark_running(run.id)
            await svc.mark_succeeded(run.id)
            # Attempts to transition again should fail.
            assert await svc.mark_failed(run.id, code="X", message="y") is False
            assert await svc.mark_cancelled(run.id) is False
            fetched = await svc.get_run(run.id)
            assert fetched is not None
            assert fetched.status == RunStatus.SUCCEEDED
        await fr.aclose()

    async def test_run_has_trace_id(self) -> None:
        """Every run should have a trace id."""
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
            assert run.trace_id  # auto-generated
            assert len(run.trace_id) > 0
        await fr.aclose()
