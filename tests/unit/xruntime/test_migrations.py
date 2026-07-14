# -*- coding: utf-8 -*-
"""Phase 2 TDD: migration plan ordering and idempotency."""
import pytest

from xruntime._runtime._db import migration_plan, run_migrations


class TestMigrationPlan:
    """Migration plan is ordered and idempotent."""

    def test_migration_plan_is_ordered(self) -> None:
        """The plan should have a deterministic order."""
        plan = migration_plan()
        assert len(plan) > 0
        # Tenants must come before tenant_memberships (FK).
        tenants_idx = next(
            i
            for i, s in enumerate(plan)
            if "CREATE TABLE IF NOT EXISTS tenants" in s
        )
        memberships_idx = next(
            i
            for i, s in enumerate(plan)
            if "CREATE TABLE IF NOT EXISTS tenant_memberships" in s
        )
        assert tenants_idx < memberships_idx
        # Runs must come before run_steps (FK).
        runs_idx = next(
            i
            for i, s in enumerate(plan)
            if "CREATE TABLE IF NOT EXISTS runs" in s
        )
        steps_idx = next(
            i
            for i, s in enumerate(plan)
            if "CREATE TABLE IF NOT EXISTS run_steps" in s
        )
        assert runs_idx < steps_idx

    def test_migration_plan_all_if_not_exists(self) -> None:
        """All CREATE statements should be idempotent (IF NOT EXISTS)."""
        plan = migration_plan()
        for stmt in plan:
            if "CREATE TABLE" in stmt:
                assert "IF NOT EXISTS" in stmt
            elif "CREATE INDEX" in stmt:
                assert "IF NOT EXISTS" in stmt

    @pytest.mark.asyncio
    async def test_migration_idempotent_mock(self) -> None:
        """run_migrations should be callable twice without error."""
        from contextlib import asynccontextmanager

        all_executed: list[str] = []

        class _MockConn:
            async def execute(self, stmt: str) -> None:
                all_executed.append(stmt)

        class _TrackingPool:
            @asynccontextmanager
            async def acquire(self):
                yield _MockConn()

            async def close(self) -> None:
                pass

        pool = _TrackingPool()
        count1 = await run_migrations(pool)
        count2 = await run_migrations(pool)
        assert count1 == count2
        assert count1 > 0
        # Both runs executed the same statements.
        assert len(all_executed) == count1 + count2
