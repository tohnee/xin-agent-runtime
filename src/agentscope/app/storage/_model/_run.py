# -*- coding: utf-8 -*-
"""RunRecord - durable execution state for every chat run.

A ``RunRecord`` is the governance contract for a single agent
execution: it carries tenant/user/agent/session identity, protocol,
status, idempotency key, trace id, parent run id, plan, and structured
error. Terminal states are immutable.

Status machine::

    created -> queued -> running -> succeeded
                                  -> failed
                                  -> cancelling -> cancelled
                                  -> expired
                                  -> waiting_user
                                  -> waiting_external_tool

Terminal states (immutable after entry): ``succeeded``, ``failed``,
``cancelled``, ``expired``.
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from ._base import _RecordBase
from ...._utils._common import _generate_id


class RunStatus(str, Enum):
    """The lifecycle status of a run.

    Values:
        CREATED: Just created, not yet queued.
        QUEUED: Queued for execution.
        RUNNING: Actively executing.
        WAITING_USER: Paused waiting for user input.
        WAITING_EXTERNAL_TOOL: Paused waiting for external tool result.
        CANCELLING: Cancellation requested, in progress.
        CANCELLED: Cancelled (terminal).
        FAILED: Failed (terminal).
        SUCCEEDED: Succeeded (terminal).
        EXPIRED: Expired / timed out (terminal).
    """

    CREATED = "created"
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_USER = "waiting_user"
    WAITING_EXTERNAL_TOOL = "waiting_external_tool"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"
    FAILED = "failed"
    SUCCEEDED = "succeeded"
    EXPIRED = "expired"


# Terminal states: once entered, no further transition is allowed.
_TERMINAL_STATUSES: frozenset[RunStatus] = frozenset(
    {
        RunStatus.SUCCEEDED,
        RunStatus.FAILED,
        RunStatus.CANCELLED,
        RunStatus.EXPIRED,
    },
)

# Allowed transitions: source -> set of valid targets.
_ALLOWED_TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    RunStatus.CREATED: frozenset(
        {
            RunStatus.QUEUED,
            RunStatus.RUNNING,
            RunStatus.WAITING_USER,
            RunStatus.CANCELLED,
            RunStatus.FAILED,
        },
    ),
    RunStatus.QUEUED: frozenset(
        {
            RunStatus.RUNNING,
            RunStatus.CANCELLED,
            RunStatus.FAILED,
            RunStatus.EXPIRED,
        },
    ),
    RunStatus.RUNNING: frozenset(
        {
            RunStatus.WAITING_USER,
            RunStatus.WAITING_EXTERNAL_TOOL,
            RunStatus.CANCELLING,
            RunStatus.CANCELLED,
            RunStatus.FAILED,
            RunStatus.SUCCEEDED,
            RunStatus.EXPIRED,
        },
    ),
    RunStatus.WAITING_USER: frozenset(
        {
            RunStatus.RUNNING,
            RunStatus.CANCELLING,
            RunStatus.CANCELLED,
            RunStatus.FAILED,
            RunStatus.EXPIRED,
        },
    ),
    RunStatus.WAITING_EXTERNAL_TOOL: frozenset(
        {
            RunStatus.RUNNING,
            RunStatus.CANCELLING,
            RunStatus.CANCELLED,
            RunStatus.FAILED,
            RunStatus.EXPIRED,
        },
    ),
    RunStatus.CANCELLING: frozenset(
        {
            RunStatus.CANCELLED,
            RunStatus.FAILED,
        },
    ),
}


class RunError(BaseModel):
    """Structured error attached to a failed run.

    Args:
        code (`str`): Machine-readable error code.
        message (`str`): Human-readable error message.
        failed_step_id (`str | None`): The step id where the error
            originated, if applicable.
    """

    code: str
    message: str
    failed_step_id: str | None = None


class RunRecord(_RecordBase):
    """A durable record of a single agent execution.

    Args:
        tenant_id (`str`): Owning tenant.
        user_id (`str`): Owning user.
        agent_id (`str`): The agent executed.
        session_id (`str`): The session the run belongs to.
        protocol (`str`): Source protocol (``"anthropic"`` etc.).
        status (`RunStatus`): Lifecycle status.
        idempotency_key (`str | None`): Client-supplied idempotency key.
        trace_id (`str`): Distributed trace id.
        parent_run_id (`str | None`): Parent run id for sub-runs.
        plan (`dict[str, Any] | None`): Serialized RuntimeExecutionPlan.
        error (`RunError | None`): Structured error on failure.
        ended_at (`datetime | None`): Terminal timestamp.
    """

    tenant_id: str
    user_id: str
    agent_id: str
    session_id: str
    protocol: str
    status: RunStatus = RunStatus.CREATED
    idempotency_key: str | None = None
    trace_id: str = Field(default_factory=_generate_id)
    parent_run_id: str | None = None
    plan: dict[str, Any] | None = None
    error: RunError | None = None
    ended_at: datetime | None = None

    def transition_to(self, target: RunStatus) -> bool:
        """Attempt a status transition.

        Args:
            target (`RunStatus`): The target status.

        Returns:
            `bool`: ``True`` if the transition was applied, ``False``
                if it was rejected (invalid source->target, or source
                is terminal).
        """
        if self.status in _TERMINAL_STATUSES:
            return False
        allowed = _ALLOWED_TRANSITIONS.get(self.status, frozenset())
        if target not in allowed:
            return False
        self.status = target
        self.updated_at = datetime.now()
        if target in _TERMINAL_STATUSES:
            self.ended_at = self.updated_at
        return True

    def fail(self, error: RunError) -> bool:
        """Transition to ``failed`` with a structured error.

        Args:
            error (`RunError`): The error to attach.

        Returns:
            `bool`: ``True`` if the transition was applied.
        """
        if not self.transition_to(RunStatus.FAILED):
            return False
        self.error = error
        return True
