# -*- coding: utf-8 -*-
"""Phase 1 TDD: RunReaper stale-run expiry.

Tests that the reaper correctly identifies and expires runs that have
been stuck in a non-terminal status beyond the configured TTL.
"""
import pytest
import fakeredis.aioredis
from datetime import datetime, timedelta

from agentscope.app.storage import RedisStorage
from agentscope.app.storage._model import RunRecord, RunStatus
from agentscope.app._manager._run_reaper import RunReaper


def _make_storage(fr: fakeredis.aioredis.FakeRedis) -> RedisStorage:
    """Build a fakeredis-backed RedisStorage."""

    class _S(RedisStorage):
        async def __aenter__(self) -> "_S":  # type: ignore[override]
            self._client = fr
            return self

        async def aclose(self) -> None:
            self._client = None

    return _S()


class TestRunReaper:
    """RunReaper sweep logic."""

    @pytest.mark.asyncio
    async def test_sweep_expires_stale_running_run(self) -> None:
        """A running run older than the TTL should be expired."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            run = RunRecord(
                tenant_id="default",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
            )
            run.transition_to(RunStatus.RUNNING)
            # Backdate the run so it's older than 1 second.
            run.created_at = datetime.now() - timedelta(seconds=10)
            await storage.upsert_run(run)

            reaper = RunReaper(
                storage,
                max_run_age_seconds=1,
                interval_seconds=60,
            )
            expired = await reaper.sweep_once()
            assert expired == 1
            fetched = await storage.get_run(run.id)
            assert fetched is not None
            assert fetched.status == RunStatus.EXPIRED
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_sweep_skips_terminal_runs(self) -> None:
        """Terminal runs should not be reaped."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            run = RunRecord(
                tenant_id="default",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
            )
            run.transition_to(RunStatus.RUNNING)
            run.transition_to(RunStatus.SUCCEEDED)
            run.created_at = datetime.now() - timedelta(hours=2)
            await storage.upsert_run(run)

            reaper = RunReaper(
                storage,
                max_run_age_seconds=1,
                interval_seconds=60,
            )
            expired = await reaper.sweep_once()
            assert expired == 0
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_sweep_skips_recent_runs(self) -> None:
        """Recent non-terminal runs should not be reaped."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            run = RunRecord(
                tenant_id="default",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
            )
            run.transition_to(RunStatus.RUNNING)
            await storage.upsert_run(run)

            reaper = RunReaper(
                storage,
                max_run_age_seconds=3600,
                interval_seconds=60,
            )
            expired = await reaper.sweep_once()
            assert expired == 0
        await fr.aclose()

    @pytest.mark.asyncio
    async def test_start_stop_does_not_raise(self) -> None:
        """start/stop should be safe to call and not raise."""
        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
        storage = _make_storage(fr)
        async with storage:
            reaper = RunReaper(
                storage,
                max_run_age_seconds=3600,
                interval_seconds=1,
            )
            await reaper.start()
            await reaper.stop()
        await fr.aclose()
