# -*- coding: utf-8 -*-
"""Idempotent migration runner for the PostgreSQL schema.

Runs ``CREATE TABLE IF NOT EXISTS`` statements so running migrations
twice is a no-op. Production deployments should call
:func:`run_migrations` on startup.
"""
from __future__ import annotations

from typing import Any

_MIGRATIONS: list[str] = [
    """
    CREATE TABLE IF NOT EXISTS tenants (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        email TEXT,
        created_at TIMESTAMP DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS tenant_memberships (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        role TEXT NOT NULL,
        active BOOLEAN DEFAULT TRUE,
        created_at TIMESTAMP DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS agents (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        name TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS sessions (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        agent_id TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT NOW()
    )
    """,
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
    """
    CREATE TABLE IF NOT EXISTS run_steps (
        id TEXT PRIMARY KEY,
        run_id TEXT NOT NULL REFERENCES runs(id),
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
    """
    CREATE TABLE IF NOT EXISTS audit_events (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        user_id TEXT,
        action TEXT NOT NULL,
        resource_type TEXT,
        resource_id TEXT,
        decision TEXT,
        timestamp TIMESTAMP DEFAULT NOW(),
        metadata JSONB
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS policy_decisions (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        principal_id TEXT,
        action TEXT NOT NULL,
        effect TEXT NOT NULL,
        reason TEXT,
        version TEXT,
        timestamp TIMESTAMP DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS credentials (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        user_id TEXT NOT NULL,
        key_hash TEXT NOT NULL,
        scopes JSONB,
        expires_at TIMESTAMP,
        revoked BOOLEAN DEFAULT FALSE,
        last_used_at TIMESTAMP,
        created_at TIMESTAMP DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS model_usage_events (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        model_id TEXT NOT NULL,
        provider TEXT NOT NULL,
        input_tokens INT NOT NULL,
        output_tokens INT NOT NULL,
        cached_tokens INT DEFAULT 0,
        cost_usd FLOAT NOT NULL,
        run_id TEXT,
        step_id TEXT,
        created_at TIMESTAMP DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS knowledge_bases (
        id TEXT PRIMARY KEY,
        tenant_id TEXT NOT NULL,
        name TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS documents (
        id TEXT PRIMARY KEY,
        kb_id TEXT NOT NULL,
        tenant_id TEXT NOT NULL,
        content_hash TEXT NOT NULL,
        version TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT NOW()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS document_chunks (
        id TEXT PRIMARY KEY,
        document_id TEXT NOT NULL,
        tenant_id TEXT NOT NULL,
        content TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT NOW()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_runs_tenant ON runs(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_runs_idem ON runs(tenant_id, idempotency_key)",
    "CREATE INDEX IF NOT EXISTS idx_steps_run ON run_steps(run_id)",
    "CREATE INDEX IF NOT EXISTS idx_audit_tenant ON audit_events(tenant_id)",
    "CREATE INDEX IF NOT EXISTS idx_usage_tenant ON model_usage_events(tenant_id)",
]


async def run_migrations(pool: Any) -> int:
    """Run all migrations against a connection pool.

    Migrations are idempotent: running twice is a no-op.

    Args:
        pool (`Any`): An asyncpg connection pool.

    Returns:
        `int`: Number of statements executed.
    """
    count = 0
    async with pool.acquire() as conn:
        for stmt in _MIGRATIONS:
            await conn.execute(stmt)
            count += 1
    return count


def migration_plan() -> list[str]:
    """Return the ordered migration statements.

    Returns:
        `list[str]`: The migration statements in order.
    """
    return list(_MIGRATIONS)
