# -*- coding: utf-8 -*-
"""PostgreSQL durable storage for run/step records.

When ``asyncpg`` is installed and a PostgreSQL is reachable, uses a
real connection pool. Otherwise, falls back to an in-memory backend
so tests run without a database.

Usage::

    store = PostgresRunStore(host="localhost", database="xruntime")
    async with store:
        run = await store.create_run(...)
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Self

from agentscope.app.storage._model import (
    RunError,
    RunRecord,
    RunStatus,
    RunStepRecord,
    StepStatus,
    StepType,
)


class _InMemoryBackend:
    """In-memory fallback for tests."""

    def __init__(self) -> None:
        self._runs: dict[str, RunRecord] = {}
        self._steps: dict[str, RunStepRecord] = {}
        self._idem: dict[str, str] = {}

    async def upsert_run(self, run: RunRecord) -> str:
        self._runs[run.id] = run
        if run.idempotency_key:
            self._idem[f"{run.tenant_id}:{run.idempotency_key}"] = run.id
        return run.id

    async def get_run(self, run_id: str) -> RunRecord | None:
        return self._runs.get(run_id)

    async def get_by_idem(
        self,
        tenant_id: str,
        key: str,
    ) -> RunRecord | None:
        rid = self._idem.get(f"{tenant_id}:{key}")
        return self._runs.get(rid) if rid else None

    async def list_runs(
        self,
        tenant_id: str,
        session_id: str | None = None,
        limit: int = 50,
    ) -> list[RunRecord]:
        runs = [
            r
            for r in self._runs.values()
            if r.tenant_id == tenant_id
            and (session_id is None or r.session_id == session_id)
        ]
        runs.sort(key=lambda r: r.created_at, reverse=True)
        return runs[:limit]

    async def upsert_step(self, step: RunStepRecord) -> str:
        self._steps[step.id] = step
        return step.id

    async def get_step(self, step_id: str) -> RunStepRecord | None:
        return self._steps.get(step_id)

    async def list_steps(self, run_id: str) -> list[RunStepRecord]:
        steps = [s for s in self._steps.values() if s.run_id == run_id]
        steps.sort(key=lambda s: s.created_at)
        return steps


class PostgresRunStore:
    """PostgreSQL-backed run/step store with in-memory fallback.

    Args:
        dsn (`str`): PostgreSQL connection string. If None or
            unreachable, falls back to in-memory.
    """

    def __init__(self, dsn: str | None = None) -> None:
        """Initialize the store.

        Args:
            dsn (`str | None`): PostgreSQL DSN. None = in-memory.
        """
        self._dsn = dsn
        self._pool: Any = None
        self._fallback: _InMemoryBackend | None = None

    async def __aenter__(self) -> Self:
        """Connect to PostgreSQL or fall back to in-memory."""
        if self._dsn:
            try:
                import asyncpg  # type: ignore

                self._pool = await asyncpg.create_pool(self._dsn)
                await self._migrate()
            except Exception:
                self._pool = None
                self._fallback = _InMemoryBackend()
        else:
            self._fallback = _InMemoryBackend()
        return self

    async def __aexit__(self, *args: Any) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        """Close the pool."""
        if self._pool:
            await self._pool.close()
            self._pool = None
        self._fallback = None

    async def _migrate(self) -> None:
        """Idempotent CREATE TABLE IF NOT EXISTS."""
        if not self._pool:
            return
        async with self._pool.acquire() as conn:
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL,
                    user_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    protocol TEXT NOT NULL,
                    status TEXT NOT NULL,
                    trace_id TEXT NOT NULL,
                    idempotency_key TEXT,
                    parent_run_id TEXT,
                    plan JSONB,
                    error JSONB,
                    ended_at TIMESTAMP,
                    created_at TIMESTAMP DEFAULT NOW(),
                    updated_at TIMESTAMP DEFAULT NOW()
                )
                """,
            )
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS run_steps (
                    id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    tenant_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    input JSONB,
                    output JSONB,
                    error TEXT,
                    policy_decision_id TEXT,
                    ended_at TIMESTAMP,
                    created_at TIMESTAMP DEFAULT NOW(),
                    updated_at TIMESTAMP DEFAULT NOW()
                )
                """,
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_runs_tenant "
                "ON runs(tenant_id)",
            )
            await conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_runs_idem "
                "ON runs(tenant_id, idempotency_key)",
            )

    @property
    def _back(self) -> _InMemoryBackend:
        if self._fallback is None:
            raise RuntimeError("PostgresRunStore not entered")
        return self._fallback

    async def upsert_run(self, run: RunRecord) -> str:
        """Persist a run."""
        if self._pool:
            async with self._pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO runs (id, tenant_id, user_id, agent_id,
                        session_id, protocol, status, trace_id,
                        idempotency_key, parent_run_id, plan, error,
                        ended_at, created_at, updated_at)
                    VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)
                    ON CONFLICT (id) DO UPDATE SET
                        status=EXCLUDED.status, error=EXCLUDED.error,
                        ended_at=EXCLUDED.ended_at, updated_at=NOW()
                    """,
                    run.id, run.tenant_id, run.user_id, run.agent_id,
                    run.session_id, run.protocol, run.status.value,
                    run.trace_id, run.idempotency_key, run.parent_run_id,
                    str(run.plan) if run.plan else None,
                    run.error.model_dump_json() if run.error else None,
                    run.ended_at, run.created_at, run.updated_at,
                )
            return run.id
        return await self._back.upsert_run(run)

    async def get_run(self, run_id: str) -> RunRecord | None:
        """Fetch a run by id."""
        if self._pool:
            async with self._pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT * FROM runs WHERE id=$1", run_id,
                )
                return self._row_to_run(row) if row else None
        return await self._back.get_run(run_id)

    async def get_run_by_idempotency_key(
        self,
        tenant_id: str,
        idempotency_key: str,
    ) -> RunRecord | None:
        """Fetch a run by idempotency key."""
        if self._pool:
            async with self._pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT * FROM runs WHERE tenant_id=$1 "
                    "AND idempotency_key=$2",
                    tenant_id, idempotency_key,
                )
                return self._row_to_run(row) if row else None
        return await self._back.get_by_idem(tenant_id, idempotency_key)

    async def list_runs(
        self,
        tenant_id: str,
        session_id: str | None = None,
        limit: int = 50,
    ) -> list[RunRecord]:
        """List runs for a tenant."""
        if self._pool:
            async with self._pool.acquire() as conn:
                if session_id:
                    rows = await conn.fetch(
                        "SELECT * FROM runs WHERE tenant_id=$1 "
                        "AND session_id=$2 ORDER BY created_at DESC LIMIT $3",
                        tenant_id, session_id, limit,
                    )
                else:
                    rows = await conn.fetch(
                        "SELECT * FROM runs WHERE tenant_id=$1 "
                        "ORDER BY created_at DESC LIMIT $2",
                        tenant_id, limit,
                    )
                return [self._row_to_run(r) for r in rows]
        return await self._back.list_runs(tenant_id, session_id, limit)

    async def upsert_run_step(self, step: RunStepRecord) -> str:
        """Persist a step."""
        if self._pool:
            async with self._pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO run_steps (id, run_id, tenant_id,
                        session_id, type, status, input, output, error,
                        policy_decision_id, ended_at, created_at, updated_at)
                    VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13)
                    ON CONFLICT (id) DO UPDATE SET
                        status=EXCLUDED.status, output=EXCLUDED.output,
                        error=EXCLUDED.error, ended_at=EXCLUDED.ended_at,
                        updated_at=NOW()
                    """,
                    step.id, step.run_id, step.tenant_id,
                    step.session_id, step.type.value, step.status.value,
                    str(step.input) if step.input else None,
                    str(step.output) if step.output else None,
                    step.error, step.policy_decision_id,
                    step.ended_at, step.created_at, step.updated_at,
                )
            return step.id
        return await self._back.upsert_step(step)

    async def get_run_step(self, step_id: str) -> RunStepRecord | None:
        """Fetch a step by id."""
        if self._pool:
            async with self._pool.acquire() as conn:
                row = await conn.fetchrow(
                    "SELECT * FROM run_steps WHERE id=$1", step_id,
                )
                return self._row_to_step(row) if row else None
        return await self._back.get_step(step_id)

    async def list_run_steps(self, run_id: str) -> list[RunStepRecord]:
        """List steps for a run."""
        if self._pool:
            async with self._pool.acquire() as conn:
                rows = await conn.fetch(
                    "SELECT * FROM run_steps WHERE run_id=$1 "
                    "ORDER BY created_at",
                    run_id,
                )
                return [self._row_to_step(r) for r in rows]
        return await self._back.list_steps(run_id)

    def _row_to_run(self, row: Any) -> RunRecord:
        """Convert a DB row to RunRecord."""
        import json

        error = None
        err_raw = row.get("error")
        if err_raw:
            err_data = json.loads(err_raw) if isinstance(err_raw, str) else err_raw
            error = RunError(**err_data)
        return RunRecord(
            id=row["id"],
            tenant_id=row["tenant_id"],
            user_id=row["user_id"],
            agent_id=row["agent_id"],
            session_id=row["session_id"],
            protocol=row["protocol"],
            status=RunStatus(row["status"]),
            trace_id=row["trace_id"],
            idempotency_key=row.get("idempotency_key"),
            parent_run_id=row.get("parent_run_id"),
            error=error,
            ended_at=row.get("ended_at"),
            created_at=row.get("created_at", datetime.now()),
            updated_at=row.get("updated_at", datetime.now()),
        )

    def _row_to_step(self, row: Any) -> RunStepRecord:
        """Convert a DB row to RunStepRecord."""
        return RunStepRecord(
            id=row["id"],
            run_id=row["run_id"],
            tenant_id=row["tenant_id"],
            session_id=row["session_id"],
            type=StepType(row["type"]),
            status=StepStatus(row["status"]),
            error=row.get("error"),
            policy_decision_id=row.get("policy_decision_id"),
            ended_at=row.get("ended_at"),
            created_at=row.get("created_at", datetime.now()),
            updated_at=row.get("updated_at", datetime.now()),
        )
