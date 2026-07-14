# -*- coding: utf-8 -*-
"""Phase 1 TDD: RunService lifecycle management.

Tests for the RunService that creates run records, records steps, and
marks terminal states. The service is the single entry point for run
lifecycle management.
"""
from typing import Any

import pytest
import fakeredis.aioredis

from agentscope.app.storage import RedisStorage
from agentscope.app.storage._model import (
    RunRecord,
    RunStatus,
    RunStepRecord,
    StepStatus,
    StepType,
)
from agentscope.app._service._run import RunService


def _make_storage(fr: fakeredis.aioredis.FakeRedis) -> RedisStorage:
    """Build a fakeredis-backed RedisStorage."""

    class _S(RedisStorage):
        async def __aenter__(self) -> "_S":  # type: ignore[override]
            self._client = fr
            return self

        async def aclose(self) -> None:
            self._client = None

    return _S()


class TestRunServiceCreateRun:
    """RunService.create_run."""

    @pytest.mark.asyncio
    async def test_create_run_persists_record(self) -> None:
        """create_run should persist a RunRecord in ``created`` status."""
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
            assert run.status == RunStatus.CREATED
            fetched = await storage.get_run(run.id)
            assert fetched is not None
            assert fetched.id == run.id
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_create_run_with_idempotency_key(self) -> None:
        """Same idempotency key should return the existing run."""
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
                idempotency_key="idem-1",
            )
            run2 = await svc.create_run(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
                idempotency_key="idem-1",
            )
            assert run1.id == run2.id
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_create_run_with_trace_id(self) -> None:
        """create_run should accept an explicit trace_id."""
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
                trace_id="trace-xyz",
            )
            assert run.trace_id == "trace-xyz"
        await fr.aclose()


class TestRunServiceStepRecording:
    """RunService step recording."""

    @pytest.mark.asyncio
    async def test_record_model_call_step(self) -> None:
        """record_step should persist a MODEL_CALL step."""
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
            step = await svc.record_step(
                run_id=run.id,
                step_type=StepType.MODEL_CALL,
            )
            assert step.type == StepType.MODEL_CALL
            assert step.status == StepStatus.CREATED
            fetched = await storage.get_run_step(step.id)
            assert fetched is not None
            assert fetched.run_id == run.id
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_record_tool_call_step(self) -> None:
        """record_step should persist a TOOL_CALL step."""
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
            step = await svc.record_step(
                run_id=run.id,
                step_type=StepType.TOOL_CALL,
                input_data={"tool_name": "Bash", "command": "ls"},
            )
            assert step.input == {"tool_name": "Bash", "command": "ls"}
        await fr.aclose()


class TestRunServiceTerminalStates:
    """RunService terminal state transitions."""

    @pytest.mark.asyncio
    async def test_mark_succeeded(self) -> None:
        """mark_succeeded should transition run to succeeded."""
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
            fetched = await storage.get_run(run.id)
            assert fetched is not None
            assert fetched.status == RunStatus.SUCCEEDED
            assert fetched.ended_at is not None
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_mark_failed_with_error(self) -> None:
        """mark_failed should attach a structured error."""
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
            await svc.mark_failed(
                run.id,
                code="MODEL_ERROR",
                message="provider returned 500",
                failed_step_id="step-1",
            )
            fetched = await storage.get_run(run.id)
            assert fetched is not None
            assert fetched.status == RunStatus.FAILED
            assert fetched.error is not None
            assert fetched.error.code == "MODEL_ERROR"
            assert fetched.error.failed_step_id == "step-1"
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_mark_cancelled(self) -> None:
        """mark_cancelled should transition through cancelling to cancelled."""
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
            fetched = await storage.get_run(run.id)
            assert fetched is not None
            assert fetched.status == RunStatus.CANCELLED
        await fr.aclose()
