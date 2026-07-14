# -*- coding: utf-8 -*-
"""Phase 2 TDD: PostgreSQL run store with in-memory fallback."""
import pytest

from agentscope.app.storage._postgres_run_store import PostgresRunStore
from agentscope.app.storage._model import (
    RunRecord,
    RunStatus,
    RunStepRecord,
    StepStatus,
    StepType,
)


class TestPostgresRunStore:
    """PostgresRunStore CRUD (in-memory fallback)."""

    @pytest.mark.asyncio
    async def test_upsert_and_get_run(self) -> None:
        """upsert_run then get_run returns the record."""
        store = PostgresRunStore(dsn=None)
        async with store:
            run = RunRecord(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
            )
            await store.upsert_run(run)
            fetched = await store.get_run(run.id)
            assert fetched is not None
            assert fetched.id == run.id
            assert fetched.tenant_id == "t1"

    @pytest.mark.asyncio
    async def test_get_run_missing_returns_none(self) -> None:
        """get_run for missing id returns None."""
        store = PostgresRunStore(dsn=None)
        async with store:
            assert await store.get_run("missing") is None

    @pytest.mark.asyncio
    async def test_idempotency_key_lookup(self) -> None:
        """get_run_by_idempotency_key finds the run."""
        store = PostgresRunStore(dsn=None)
        async with store:
            run = RunRecord(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
                idempotency_key="idem-1",
            )
            await store.upsert_run(run)
            fetched = await store.get_run_by_idempotency_key("t1", "idem-1")
            assert fetched is not None
            assert fetched.id == run.id
            # Cross-tenant isolation.
            assert (
                await store.get_run_by_idempotency_key("t2", "idem-1")
                is None
            )

    @pytest.mark.asyncio
    async def test_list_runs_tenant_scoped(self) -> None:
        """list_runs only returns runs for the tenant."""
        store = PostgresRunStore(dsn=None)
        async with store:
            for _ in range(2):
                await store.upsert_run(
                    RunRecord(
                        tenant_id="t1",
                        user_id="u1",
                        agent_id="a1",
                        session_id="s1",
                        protocol="anthropic",
                    ),
                )
            await store.upsert_run(
                RunRecord(
                    tenant_id="t2",
                    user_id="u1",
                    agent_id="a1",
                    session_id="s1",
                    protocol="anthropic",
                ),
            )
            t1_runs = await store.list_runs("t1")
            assert len(t1_runs) == 2
            t2_runs = await store.list_runs("t2")
            assert len(t2_runs) == 1

    @pytest.mark.asyncio
    async def test_list_runs_session_filter(self) -> None:
        """list_runs filtered by session."""
        store = PostgresRunStore(dsn=None)
        async with store:
            await store.upsert_run(
                RunRecord(
                    tenant_id="t1",
                    user_id="u1",
                    agent_id="a1",
                    session_id="s1",
                    protocol="anthropic",
                ),
            )
            await store.upsert_run(
                RunRecord(
                    tenant_id="t1",
                    user_id="u1",
                    agent_id="a1",
                    session_id="s2",
                    protocol="anthropic",
                ),
            )
            runs = await store.list_runs("t1", session_id="s1")
            assert len(runs) == 1
            assert runs[0].session_id == "s1"

    @pytest.mark.asyncio
    async def test_upsert_and_get_step(self) -> None:
        """upsert_run_step then get_run_step."""
        store = PostgresRunStore(dsn=None)
        async with store:
            run = RunRecord(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
            )
            await store.upsert_run(run)
            step = RunStepRecord(
                run_id=run.id,
                tenant_id="t1",
                session_id="s1",
                type=StepType.MODEL_CALL,
            )
            await store.upsert_run_step(step)
            fetched = await store.get_run_step(step.id)
            assert fetched is not None
            assert fetched.run_id == run.id

    @pytest.mark.asyncio
    async def test_list_steps_ordered(self) -> None:
        """list_run_steps returns creation order."""
        store = PostgresRunStore(dsn=None)
        async with store:
            run = RunRecord(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
            )
            await store.upsert_run(run)
            ids = []
            for _ in range(3):
                step = RunStepRecord(
                    run_id=run.id,
                    tenant_id="t1",
                    session_id="s1",
                    type=StepType.TOOL_CALL,
                )
                await store.upsert_run_step(step)
                ids.append(step.id)
            steps = await store.list_run_steps(run.id)
            assert [s.id for s in steps] == ids

    @pytest.mark.asyncio
    async def test_lifespan_closes_pool(self) -> None:
        """__aexit__ should close the pool/fallback."""
        store = PostgresRunStore(dsn=None)
        async with store:
            pass
        # After exit, fallback should be None.
        assert store._fallback is None

    @pytest.mark.asyncio
    async def test_run_status_persisted(self) -> None:
        """Status transitions persist."""
        store = PostgresRunStore(dsn=None)
        async with store:
            run = RunRecord(
                tenant_id="t1",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
            )
            run.transition_to(RunStatus.RUNNING)
            run.transition_to(RunStatus.SUCCEEDED)
            await store.upsert_run(run)
            fetched = await store.get_run(run.id)
            assert fetched is not None
            assert fetched.status == RunStatus.SUCCEEDED
            assert fetched.ended_at is not None

    @pytest.mark.asyncio
    async def test_supports_pagination(self) -> None:
        """list_runs respects the limit parameter."""
        store = PostgresRunStore(dsn=None)
        async with store:
            for _ in range(5):
                await store.upsert_run(
                    RunRecord(
                        tenant_id="t1",
                        user_id="u1",
                        agent_id="a1",
                        session_id="s1",
                        protocol="anthropic",
                    ),
                )
            runs = await store.list_runs("t1", limit=2)
            assert len(runs) == 2
