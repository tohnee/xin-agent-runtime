# -*- coding: utf-8 -*-
"""Tests for ApprovalGate - tool approval gate for high-risk invocations.

High-risk tools enter WAITING_APPROVAL and are denied by default until
explicitly approved. Always-denied tools never run.
"""
from __future__ import annotations

import pytest

from xruntime._runtime._tools._approval import (
    ApprovalDecision,
    ApprovalGate,
    ApprovalState,
)
from xruntime._runtime._tools._risk_classifier import (
    RiskAssessment,
    RiskLevel,
)


def _high_risk() -> RiskAssessment:
    """A HIGH-risk assessment (e.g. ``rm``)."""
    return RiskAssessment(
        level=RiskLevel.HIGH,
        requires_approval=True,
        reason="rm is destructive",
    )


def _low_risk() -> RiskAssessment:
    """A LOW-risk assessment (e.g. ``ls``)."""
    return RiskAssessment(
        level=RiskLevel.LOW,
        reason="read-only command",
    )


def _denied_risk() -> RiskAssessment:
    """An ALWAYS_DENIED assessment (e.g. ``sudo``)."""
    return RiskAssessment(
        level=RiskLevel.ALWAYS_DENIED,
        reason="sudo is always denied",
    )


class TestApprovalGate:
    """ApprovalGate blocks high-risk tools until approved."""

    def test_high_risk_command_blocked(self) -> None:
        """A high-risk command is blocked (WAITING) by default."""
        gate = ApprovalGate()
        decision = gate.request(
            tool_name="Bash",
            tool_input={"command": "rm file.txt"},
            risk=_high_risk(),
        )
        assert isinstance(decision, ApprovalDecision)
        assert decision.state is ApprovalState.WAITING
        assert decision.allowed is False
        assert decision.request_id is not None

    def test_tool_approval_resume_approved(self) -> None:
        """After approval, resume() returns APPROVED and allows execution."""
        gate = ApprovalGate()
        decision = gate.request(
            tool_name="Bash",
            tool_input={"command": "rm file.txt"},
            risk=_high_risk(),
        )
        assert decision.state is ApprovalState.WAITING

        # User approves the request.
        gate.approve(decision.request_id)

        # Resume -> approved.
        resumed = gate.resume(decision.request_id)
        assert resumed.state is ApprovalState.APPROVED
        assert resumed.allowed is True

    def test_tool_approval_resume_denied(self) -> None:
        """After denial, resume() returns DENIED and blocks execution."""
        gate = ApprovalGate()
        decision = gate.request(
            tool_name="Bash",
            tool_input={"command": "rm file.txt"},
            risk=_high_risk(),
        )
        gate.deny(decision.request_id)
        resumed = gate.resume(decision.request_id)
        assert resumed.state is ApprovalState.DENIED
        assert resumed.allowed is False

    def test_low_risk_auto_approved(self) -> None:
        """LOW-risk tools are auto-approved without waiting."""
        gate = ApprovalGate()
        decision = gate.request(
            tool_name="Bash",
            tool_input={"command": "ls"},
            risk=_low_risk(),
        )
        assert decision.state is ApprovalState.APPROVED
        assert decision.allowed is True

    def test_always_denied_never_approved(self) -> None:
        """ALWAYS_DENIED tools are denied even after explicit approval."""
        gate = ApprovalGate()
        decision = gate.request(
            tool_name="Bash",
            tool_input={"command": "sudo rm -rf /"},
            risk=_denied_risk(),
        )
        assert decision.state is ApprovalState.DENIED
        assert decision.allowed is False

        # Even approving the request id does not flip it.
        gate.approve(decision.request_id)
        resumed = gate.resume(decision.request_id)
        assert resumed.state is ApprovalState.DENIED

    def test_resume_unknown_request_denied(self) -> None:
        """Resuming an unknown request id is denied (fail closed)."""
        gate = ApprovalGate()
        resumed = gate.resume("nonexistent-request-id")
        assert resumed.state is ApprovalState.DENIED
        assert resumed.allowed is False

    def test_double_approve_is_idempotent(self) -> None:
        """Approving an already-approved request keeps it approved."""
        gate = ApprovalGate()
        decision = gate.request(
            tool_name="Bash",
            tool_input={"command": "rm file.txt"},
            risk=_high_risk(),
        )
        gate.approve(decision.request_id)
        gate.approve(decision.request_id)
        assert gate.resume(decision.request_id).state is ApprovalState.APPROVED
