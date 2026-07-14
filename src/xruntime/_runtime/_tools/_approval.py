# -*- coding: utf-8 -*-
"""Approval gate for high-risk tool invocations.

Tools classified as HIGH risk enter a WAITING_APPROVAL state and are
denied by default until a human (or policy) explicitly approves them.
ALWAYS_DENIED tools can never be approved. LOW/MEDIUM risk tools are
auto-approved.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from xruntime._runtime._tools._risk_classifier import (
    RiskAssessment,
    RiskLevel,
)


class ApprovalState(Enum):
    """State of an approval request.

    Attributes:
        APPROVED: The request is approved; execution may proceed.
        DENIED: The request is denied; execution must not proceed.
        WAITING: The request is pending human/policy decision.
    """

    APPROVED = "approved"
    DENIED = "denied"
    WAITING = "waiting"

    @property
    def allowed(self) -> bool:
        """Whether this state permits execution."""
        return self is ApprovalState.APPROVED


@dataclass
class ApprovalDecision:
    """Result of an approval request.

    Attributes:
        state (`ApprovalState`): The approval state.
        request_id (`str`): Unique id for resuming the request.
        reason (`str | None`): Human-readable explanation.
        tool_name (`str`): The tool that requested approval.
        tool_input (`dict[str, Any]`): The tool input that was assessed.
    """

    state: ApprovalState
    request_id: str
    reason: str | None = None
    tool_name: str = ""
    tool_input: dict[str, Any] = field(default_factory=dict)

    @property
    def allowed(self) -> bool:
        """Whether execution is permitted."""
        return self.state.allowed


@dataclass
class _PendingRequest:
    """Internal record of a pending approval request."""

    tool_name: str
    tool_input: dict[str, Any]
    risk: RiskAssessment
    state: ApprovalState = ApprovalState.WAITING


class ApprovalGate:
    """Gate that blocks high-risk tools until approved.

    Maintains pending approval requests in memory. Each request is
    identified by a unique id that callers use to approve, deny, or
    resume the decision.
    """

    def __init__(self) -> None:
        """Initialize the gate with no pending requests."""
        self._requests: dict[str, _PendingRequest] = {}

    def request(
        self,
        tool_name: str,
        tool_input: dict[str, Any],
        risk: RiskAssessment,
    ) -> ApprovalDecision:
        """Request approval for a tool invocation.

        Args:
            tool_name (`str`): The name of the tool.
            tool_input (`dict[str, Any]`): The tool's input arguments.
            risk (`RiskAssessment`): The risk assessment for this
                invocation.

        Returns:
            `ApprovalDecision`: The initial decision. HIGH-risk
            invocations return ``WAITING``; LOW/MEDIUM return
            ``APPROVED``; ALWAYS_DENIED returns ``DENIED``.
        """
        if risk.level is RiskLevel.ALWAYS_DENIED:
            return ApprovalDecision(
                state=ApprovalState.DENIED,
                request_id=self._new_id(),
                reason=risk.reason or "always denied",
                tool_name=tool_name,
                tool_input=tool_input,
            )

        if risk.level is RiskLevel.HIGH:
            request_id = self._new_id()
            self._requests[request_id] = _PendingRequest(
                tool_name=tool_name,
                tool_input=tool_input,
                risk=risk,
                state=ApprovalState.WAITING,
            )
            return ApprovalDecision(
                state=ApprovalState.WAITING,
                request_id=request_id,
                reason=risk.reason or "high-risk requires approval",
                tool_name=tool_name,
                tool_input=tool_input,
            )

        # LOW and MEDIUM are auto-approved.
        return ApprovalDecision(
            state=ApprovalState.APPROVED,
            request_id=self._new_id(),
            reason=risk.reason or "auto-approved",
            tool_name=tool_name,
            tool_input=tool_input,
        )

    def approve(self, request_id: str) -> None:
        """Mark a pending request as approved.

        No-op for unknown or already-resolved requests (idempotent),
        and cannot flip an ALWAYS_DENIED decision (those requests are
        not stored as pending).

        Args:
            request_id (`str`): The request id from ``request``.
        """
        req = self._requests.get(request_id)
        if req is not None:
            req.state = ApprovalState.APPROVED

    def deny(self, request_id: str) -> None:
        """Mark a pending request as denied.

        Args:
            request_id (`str`): The request id from ``request``.
        """
        req = self._requests.get(request_id)
        if req is not None:
            req.state = ApprovalState.DENIED

    def check(self, request_id: str) -> ApprovalDecision:
        """Return the current decision for a request id.

        Args:
            request_id (`str`): The request id.

        Returns:
            `ApprovalDecision`: The current state. Unknown ids return
            ``DENIED`` (fail closed).
        """
        req = self._requests.get(request_id)
        if req is None:
            return ApprovalDecision(
                state=ApprovalState.DENIED,
                request_id=request_id,
                reason="unknown request id",
            )
        return ApprovalDecision(
            state=req.state,
            request_id=request_id,
            reason=req.risk.reason,
            tool_name=req.tool_name,
            tool_input=req.tool_input,
        )

    def resume(self, request_id: str) -> ApprovalDecision:
        """Resume a previously-blocked request after a decision.

        Args:
            request_id (`str`): The request id.

        Returns:
            `ApprovalDecision`: The current decision. Unknown ids
            return ``DENIED`` (fail closed).
        """
        return self.check(request_id)

    @staticmethod
    def _new_id() -> str:
        """Generate a unique request id."""
        return uuid.uuid4().hex
