# -*- coding: utf-8 -*-
"""RunStepRecord - durable record of a single step within a run.

A step represents one operation: a model call, a tool call, an
approval, or an external execution. Steps are linked to their parent
run via ``run_id`` and carry a ``policy_decision_id`` when a policy
decision governed the step.

Status machine::

    created -> running -> succeeded | failed | cancelled | skipped
    created -> running -> waiting_approval -> succeeded | failed | cancelled

Terminal statuses: ``succeeded``, ``failed``, ``cancelled``, ``skipped``.
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from ._base import _RecordBase


class StepType(str, Enum):
    """The kind of operation a step represents.

    Values:
        MODEL_CALL: A chat model invocation.
        TOOL_CALL: A tool invocation.
        APPROVAL: A user / external approval gate.
        EXTERNAL_EXECUTION: An external tool execution.
        RETRIEVAL: A knowledge-base retrieval.
    """

    MODEL_CALL = "model_call"
    TOOL_CALL = "tool_call"
    APPROVAL = "approval"
    EXTERNAL_EXECUTION = "external_execution"
    RETRIEVAL = "retrieval"


class StepStatus(str, Enum):
    """The lifecycle status of a step.

    Values:
        CREATED: Just created.
        RUNNING: Actively executing.
        WAITING_APPROVAL: Waiting for an approval decision.
        SUCCEEDED: Completed successfully (terminal).
        FAILED: Failed (terminal).
        CANCELLED: Cancelled (terminal).
        SKIPPED: Skipped (terminal).
    """

    CREATED = "created"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


_TERMINAL: frozenset[StepStatus] = frozenset(
    {
        StepStatus.SUCCEEDED,
        StepStatus.FAILED,
        StepStatus.CANCELLED,
        StepStatus.SKIPPED,
    },
)

_ALLOWED: dict[StepStatus, frozenset[StepStatus]] = {
    StepStatus.CREATED: frozenset(
        {
            StepStatus.RUNNING,
            StepStatus.SKIPPED,
            StepStatus.CANCELLED,
            StepStatus.FAILED,
        },
    ),
    StepStatus.RUNNING: frozenset(
        {
            StepStatus.WAITING_APPROVAL,
            StepStatus.SUCCEEDED,
            StepStatus.FAILED,
            StepStatus.CANCELLED,
        },
    ),
    StepStatus.WAITING_APPROVAL: frozenset(
        {
            StepStatus.SUCCEEDED,
            StepStatus.FAILED,
            StepStatus.CANCELLED,
        },
    ),
}


class RunStepRecord(_RecordBase):
    """A durable record of one step within a run.

    Args:
        run_id (`str`): Parent run id.
        tenant_id (`str`): Owning tenant.
        session_id (`str`): Session id.
        type (`StepType`): Step kind.
        status (`StepStatus`): Lifecycle status.
        input (`dict[str, Any] | None`): Step input payload.
        output (`dict[str, Any] | None`): Step output payload.
        error (`str | None`): Error message on failure.
        policy_decision_id (`str | None`): Linked policy decision.
        ended_at (`datetime | None`): Terminal timestamp.
    """

    run_id: str
    tenant_id: str
    session_id: str
    type: StepType
    status: StepStatus = StepStatus.CREATED
    input: dict[str, Any] | None = None
    output: dict[str, Any] | None = None
    error: str | None = None
    policy_decision_id: str | None = None
    ended_at: datetime | None = None

    def transition_to(self, target: StepStatus) -> bool:
        """Attempt a status transition.

        Args:
            target (`StepStatus`): The target status.

        Returns:
            `bool`: ``True`` if applied, ``False`` if rejected.
        """
        if self.status in _TERMINAL:
            return False
        allowed = _ALLOWED.get(self.status, frozenset())
        if target not in allowed:
            return False
        self.status = target
        self.updated_at = datetime.now()
        if target in _TERMINAL:
            self.ended_at = self.updated_at
        return True

    def fail(self, message: str) -> bool:
        """Transition to ``failed`` with an error message.

        Args:
            message (`str`): The error message.

        Returns:
            `bool`: ``True`` if the transition was applied.
        """
        if not self.transition_to(StepStatus.FAILED):
            return False
        self.error = message
        return True
