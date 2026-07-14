# -*- coding: utf-8 -*-
"""Phase 1 TDD: RedisStorage run/step persistence integration tests.

Verifies that the RedisStorage implementation correctly persists and
retrieves RunRecord and RunStepRecord instances.
"""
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


def _make_storage(fr: fakeredis.aioredis.FakeRedis) -> RedisStorage:
    """Build a fakeredis-backed RedisStorage."""

    class _S(RedisStorage):
        async def __aenter__(self) -> "_S":  # type: ignore[override]
            self._client = fr
            return self

        async def aclose(self) -> None:
            self._client = None

    return _S()


class TestRunStepStorageRedis:
    """RedisStorage run/step CRUD."""

    @pytest.mark.asyncio
    async def test_upsert_and_get_run(self) -> None:
        """upsert_run then get_run should return the same record."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            run = RunRecord(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
            )
            await storage.upsert_run(run)
            fetched = await storage.get_run(run.id)
            assert fetched is not None
            assert fetched.id == run.id
            assert fetched.tenant_id == "t1"
            assert fetched.status == RunStatus.CREATED
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_get_run_returns_none_for_missing(self) -> None:
        """get_run should return None for a missing id."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            fetched = await storage.get_run("nonexistent")
            assert fetched is None
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_idempotency_key_lookup(self) -> None:
        """get_run_by_idempotency_key should find the run."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            run = RunRecord(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
                idempotency_key="idem-xyz",
            )
            await storage.upsert_run(run)
            fetched = await storage.get_run_by_idempotency_key(
                "t1",
                "idem-xyz",
            )
            assert fetched is not None
            assert fetched.id == run.id
            # Different tenant should not find it.
            assert (
                await storage.get_run_by_idempotency_key("t2", "idem-xyz")
                is None
            )
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_list_runs_by_tenant(self) -> None:
        """list_runs should return runs for a tenant, newest-first."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            for _ in range(3):
                run = RunRecord(
                    tenant_id="t1",
                    user_id="u1",
                    agent_id="a1",
                    session_id="s1",
                    protocol="anthropic",
                )
                await storage.upsert_run(run)
            runs = await storage.list_runs("t1")
            assert len(runs) == 3
            # Newest first.
            assert runs[0].created_at >= runs[-1].created_at
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_list_runs_by_session(self) -> None:
        """list_runs filtered by session should only return that session's runs."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            run1 = RunRecord(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
            )
            run2 = RunRecord(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s2",
                protocol="anthropic",
            )
            await storage.upsert_run(run1)
            await storage.upsert_run(run2)
            runs = await storage.list_runs("t1", session_id="s1")
            assert len(runs) == 1
            assert runs[0].session_id == "s1"
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_upsert_and_get_run_step(self) -> None:
        """upsert_run_step then get_run_step should return the same record."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            run = RunRecord(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
            )
            await storage.upsert_run(run)
            step = RunStepRecord(
                run_id=run.id,
                tenant_id="t1",
                session_id="s1",
                type=StepType.MODEL_CALL,
            )
            await storage.upsert_run_step(step)
            fetched = await storage.get_run_step(step.id)
            assert fetched is not None
            assert fetched.id == step.id
            assert fetched.run_id == run.id
            assert fetched.type == StepType.MODEL_CALL
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_list_run_steps_ordered(self) -> None:
        """list_run_steps should return steps in creation order."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            run = RunRecord(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
            )
            await storage.upsert_run(run)
            step_ids = []
            for _ in range(3):
                step = RunStepRecord(
                    run_id=run.id,
                    tenant_id="t1",
                    session_id="s1",
                    type=StepType.MODEL_CALL,
                )
                await storage.upsert_run_step(step)
                step_ids.append(step.id)
            steps = await storage.list_run_steps(run.id)
            assert len(steps) == 3
            # Creation order.
            for i, step in enumerate(steps):
                assert step.id == step_ids[i]
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_run_status_persisted(self) -> None:
        """Run status transitions should be persisted on upsert."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            run = RunRecord(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
            )
            run.transition_to(RunStatus.RUNNING)
            run.transition_to(RunStatus.SUCCEEDED)
            await storage.upsert_run(run)
            fetched = await storage.get_run(run.id)
            assert fetched is not None
            assert fetched.status == RunStatus.SUCCEEDED
            assert fetched.ended_at is not None
        await fr.aclose()
