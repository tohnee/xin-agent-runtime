# -*- coding: utf-8 -*-
"""Phase 2 TDD: cross-tenant access denied."""
import pytest

from agentscope.app.storage._postgres_run_store import PostgresRunStore
from agentscope.app.storage._model import RunRecord


class TestCrossTenantDenied:
    """Cross-tenant queries are denied (no data leaks)."""

    @pytest.mark.asyncio
    async def test_cross_tenant_run_query_denied(self) -> None:
        """Tenant A's runs should not appear in tenant B's list_runs."""
        store = PostgresRunStore(dsn=None)
        async with store:
            await store.upsert_run(
                RunRecord(
                    tenant_id="tenant-a",
                    user_id="u1",
                    agent_id="a1",
                    session_id="s1",
                    protocol="anthropic",
                ),
            )
            # Tenant B queries - should see zero runs.
            b_runs = await store.list_runs("tenant-b")
            assert len(b_runs) == 0

    @pytest.mark.asyncio
    async def test_cross_tenant_idempotency_lookup_denied(self) -> None:
        """Tenant B cannot find tenant A's run by idempotency key."""
        store = PostgresRunStore(dsn=None)
        async with store:
            await store.upsert_run(
                RunRecord(
                    tenant_id="tenant-a",
                    user_id="u1",
                    agent_id="a1",
                    session_id="s1",
                    protocol="anthropic",
                    idempotency_key="shared-key",
                ),
            )
            # Tenant B tries the same key.
            assert (
                await store.get_run_by_idempotency_key(
                    "tenant-b",
                    "shared-key",
                )
                is None
            )
            # Tenant A finds it.
            assert (
                await store.get_run_by_idempotency_key(
                    "tenant-a",
                    "shared-key",
                )
                is not None
            )

    @pytest.mark.asyncio
    async def test_get_run_by_id_is_global(self) -> None:
        """get_run by run_id is global (no tenant filter).

        This is by design: the run_id is a globally unique identifier.
        Tenant scoping is enforced at the list/lookup level, not at
        the direct-id level (the gateway already authenticated the
        principal before calling get_run).
        """
        store = PostgresRunStore(dsn=None)
        async with store:
            run = RunRecord(
                tenant_id="tenant-a",
                user_id="u1",
                agent_id="a1",
                session_id="s1",
                protocol="anthropic",
            )
            await store.upsert_run(run)
            # Direct id lookup works regardless of tenant context.
            fetched = await store.get_run(run.id)
            assert fetched is not None
            assert fetched.tenant_id == "tenant-a"
