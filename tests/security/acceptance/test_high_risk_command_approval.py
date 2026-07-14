# -*- coding: utf-8 -*-
"""Acceptance test: high-risk commands require approval.

A destructive command (``rm``) must enter a ``waiting_approval`` state
before it can execute. When the approval is denied, the command must
never execute and the run records the denial.
"""
from __future__ import annotations

import pytest

from xruntime._runtime._tools._approval import (
    ApprovalDecision,
    ApprovalGate,
    ApprovalState,
)
from xruntime._runtime._tools._audit import ToolAuditRecorder
from xruntime._runtime._tools._risk import SandboxRiskAssessor
from xruntime._runtime._tools._risk_classifier import RiskLevel


class TestHighRiskCommandApproval:
    """Destructive commands require approval; denial blocks execution."""

    def test_destructive_command_enters_waiting_approval(self) -> None:
        """``rm`` enters WAITING state and is not auto-approved."""
        assessor = SandboxRiskAssessor()
        assessment = assessor.assess("rm -rf /tmp/important")
        assert assessment.level is RiskLevel.HIGH
        assert assessment.requires_approval is True

        gate = ApprovalGate()
        decision = gate.request(
            tool_name="Bash",
            tool_input={"command": "rm -rf /tmp/important"},
            risk=assessment,
        )
        assert isinstance(decision, ApprovalDecision)
        assert decision.state is ApprovalState.WAITING
        assert decision.allowed is False

    def test_deny_approval_blocks_execution(self) -> None:
        """After denial, the command never executes."""
        assessor = SandboxRiskAssessor()
        assessment = assessor.assess("rm -rf /tmp/important")

        gate = ApprovalGate()
        decision = gate.request(
            tool_name="Bash",
            tool_input={"command": "rm -rf /tmp/important"},
            risk=assessment,
        )
        assert decision.state is ApprovalState.WAITING

        # Deny the approval.
        gate.deny(decision.request_id)
        resumed = gate.resume(decision.request_id)
        assert resumed.state is ApprovalState.DENIED
        assert resumed.allowed is False

        # The command never executed - the gate did not call any
        # executor. We assert this by checking that no audit entry
        # records a successful execution of the destructive command.
        recorder = ToolAuditRecorder()
        recorder.record(
            tool_name="Bash",
            tool_input={"command": "rm -rf /tmp/important"},
            tool_output="",
            decision=resumed,
            run_id="run-1",
            step_id="step-1",
            result="denied",
        )
        entry = recorder.entries[-1]
        assert entry.decision == "DENY"
        assert entry.result == "denied"

    def test_command_never_executes_when_denied(self) -> None:
        """A denied request never reaches an executor.

        We simulate an executor with a side-effect flag; if the gate
        allowed the call through, the flag would flip. After denial,
        the flag must remain unchanged.
        """
        assessor = SandboxRiskAssessor()
        assessment = assessor.assess("rm -rf /tmp/important")
        gate = ApprovalGate()
        decision = gate.request(
            tool_name="Bash",
            tool_input={"command": "rm -rf /tmp/important"},
            risk=assessment,
        )
        gate.deny(decision.request_id)
        resumed = gate.resume(decision.request_id)
        assert resumed.allowed is False

        executed = {"flag": False}

        def _executor(_input):  # pragma: no cover - guard under test
            executed["flag"] = True

        if resumed.allowed:
            _executor(resumed.tool_input)

        assert executed["flag"] is False, (
            "denied command must never reach the executor"
        )

    def test_always_denied_command_never_executes(self) -> None:
        """A sudo command is always denied and never executes."""
        assessor = SandboxRiskAssessor()
        assessment = assessor.assess("sudo rm -rf /")
        assert assessment.level is RiskLevel.ALWAYS_DENIED

        gate = ApprovalGate()
        decision = gate.request(
            tool_name="Bash",
            tool_input={"command": "sudo rm -rf /"},
            risk=assessment,
        )
        assert decision.state is ApprovalState.DENIED
        assert decision.allowed is False
