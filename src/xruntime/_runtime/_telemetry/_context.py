# -*- coding: utf-8 -*-
"""Telemetry context - carries trace/run/step/tenant ids through logs.

Every log, metric, trace, run, step, and audit record should carry
these fields when available:

    request_id, trace_id, tenant_id, user_id, workspace_id,
    agent_id, session_id, run_id, step_id, model_id, tool_name,
    policy_decision_id, protocol
"""
from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any


@dataclass
class TelemetryContext:
    """Per-request telemetry context.

    Carried via contextvars so every log/metric/trace within a request
    includes the same correlation ids.
    """

    request_id: str = ""
    trace_id: str = ""
    tenant_id: str = ""
    user_id: str = ""
    workspace_id: str = ""
    agent_id: str = ""
    session_id: str = ""
    run_id: str = ""
    step_id: str = ""
    model_id: str = ""
    tool_name: str = ""
    policy_decision_id: str = ""
    protocol: str = ""

    def to_dict(self) -> dict[str, str]:
        """Serialize to a dict (omitting empty values).

        Returns:
            `dict[str, str]`: Non-empty telemetry fields.
        """
        return {k: v for k, v in self.__dict__.items() if v}


# ContextVar for async-safe per-request telemetry.
_telemetry_ctx: ContextVar[TelemetryContext] = ContextVar(
    "telemetry_ctx",
    default=TelemetryContext(),
)


def get_telemetry_context() -> TelemetryContext:
    """Get the current telemetry context.

    Returns:
        `TelemetryContext`: The current context.
    """
    return _telemetry_ctx.get()


def set_telemetry_context(ctx: TelemetryContext) -> Any:
    """Set the telemetry context for the current async task.

    Args:
        ctx (`TelemetryContext`): The context to set.

    Returns:
        `Any`: A token to restore the previous context.
    """
    return _telemetry_ctx.set(ctx)


def reset_telemetry_context(token: Any) -> None:
    """Reset the telemetry context to a previous value.

    Args:
        token (`Any`): The token from :func:`set_telemetry_context`.
    """
    _telemetry_ctx.reset(token)


def with_telemetry(**kwargs: str) -> Any:
    """Set telemetry fields and return a token for reset.

    Args:
        **kwargs: Fields to set on the context.

    Returns:
        `Any`: A token to restore the previous context.
    """
    current = get_telemetry_context()
    new_ctx = TelemetryContext(**{**current.to_dict(), **kwargs})
    return set_telemetry_context(new_ctx)
