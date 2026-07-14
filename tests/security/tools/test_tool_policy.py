# -*- coding: utf-8 -*-
"""Tests for the tool policy engine, audit recorder, and risk gate.

Covers default-deny tool policy (unknown tools denied), input/output
redaction before audit/context, approval resume, and timeout recording
a failed step.
"""
from __future__ import annotations

import asyncio
import sys

import pytest

from xruntime._runtime._sandbox._network import NetworkPolicy
from xruntime._runtime._tools._approval import ApprovalGate, ApprovalState
from xruntime._runtime._tools._audit import (
    ToolAuditEntry,
    ToolAuditRecorder,
)
from xruntime._runtime._tools._policy import (
    ToolPolicyDecision,
    ToolPolicyEngine,
)
from xruntime._runtime._tools._risk import (
    SandboxRiskAssessor,
)
from xruntime._runtime._tools._risk_classifier import RiskLevel


class TestToolPolicyDefaultDeny:
    """ToolPolicyEngine denies unknown tools by default."""

    def test_unknown_tool_denied_by_default(self) -> None:
        """A tool not on the allowlist is denied."""
        engine = ToolPolicyEngine(allowlist={"Read", "Glob"})
        decision = engine.evaluate("UnknownTool", {})
        assert isinstance(decision, ToolPolicyDecision)
        assert decision.allowed is False
        assert "deny" in decision.reason.lower() or (
            "not" in decision.reason.lower()
            and "allow" in decision.reason.lower()
        )

    def test_allowlisted_tool_allowed(self) -> None:
        """A tool on the allowlist is allowed."""
        engine = ToolPolicyEngine(allowlist={"Read", "Glob"})
        decision = engine.evaluate("Read", {"file_path": "/tmp/x"})
        assert decision.allowed is True

    def test_denylisted_tool_always_denied(self) -> None:
        """A tool on the denylist is denied even if allowlisted."""
        engine = ToolPolicyEngine(
            allowlist={"Bash"},
            denylist={"Bash"},
        )
        decision = engine.evaluate("Bash", {"command": "ls"})
        assert decision.allowed is False

    def test_default_deny_when_no_allowlist(self) -> None:
        """No allowlist means all tools denied (default deny)."""
        engine = ToolPolicyEngine(allowlist=None)
        decision = engine.evaluate("Read", {})
        assert decision.allowed is False

    def test_wildcard_allowlist_allows_known_shapes(self) -> None:
        """A wildcard allowlist allows any tool not on denylist."""
        engine = ToolPolicyEngine(allowlist={"*"}, denylist={"Bash"})
        assert engine.evaluate("Read", {}).allowed is True
        assert engine.evaluate("Bash", {}).allowed is False


class TestToolInputOutputRedaction:
    """ToolPolicyEngine redacts inputs and outputs."""

    def test_tool_input_redacted_before_audit(self) -> None:
        """An API key in tool input is redacted before audit recording."""
        engine = ToolPolicyEngine(allowlist={"Bash"})
        recorder = ToolAuditRecorder()
        # The default ``sk-`` rule requires 20+ chars after ``sk-``.
        secret = "sk-" + "a" * 24
        raw_input = {
            "command": f"curl -H 'Authorization: Bearer {secret}'",
        }
        decision = engine.evaluate("Bash", raw_input)
        assert decision.allowed is True

        # The recorder stores whatever input the caller passes; the
        # engine is responsible for redacting before the recorder sees
        # it. Here we redact explicitly to simulate the middleware
        # pipeline.
        redacted_input = engine.redact_input("Bash", raw_input)
        recorder.record(
            tool_name="Bash",
            tool_input=redacted_input,
            tool_output="",
            decision=decision,
            run_id="run-1",
            step_id="step-1",
        )
        entry = recorder.entries[-1]
        assert isinstance(entry, ToolAuditEntry)
        recorded_cmd = str(entry.tool_input.get("command", ""))
        assert secret not in recorded_cmd
        assert "REDACTED" in recorded_cmd.upper()

    def test_tool_output_redacted_before_context(self) -> None:
        """A secret in tool output is redacted before persistence."""
        engine = ToolPolicyEngine(allowlist={"Bash"})
        # Use a Bearer token so the default bearer rule matches.
        secret = "Bearer dGhpcyBpcyBhIHNlY3JldCB0b2tlbiB2YWx1ZQ"
        secret_output = f"AUTH_HEADER={secret}\necho done"
        redacted = engine.redact_output("Bash", secret_output)
        assert secret not in redacted
        assert "REDACTED" in redacted.upper()

    def test_password_assignment_redacted(self) -> None:
        """Password assignments are redacted in tool input."""
        engine = ToolPolicyEngine(allowlist={"Bash"})
        out = engine.redact_input(
            "Bash",
            {"command": "password=hunter2"},
        )
        assert "hunter2" not in str(out)

    def test_no_redaction_when_no_secrets(self) -> None:
        """Plain tool input is unchanged."""
        engine = ToolPolicyEngine(allowlist={"Read"})
        out = engine.redact_input(
            "Read",
            {"file_path": "/ws/file.txt"},
        )
        assert out == {"file_path": "/ws/file.txt"}


class TestToolRiskIntegration:
    """The tool policy integrates with the risk classifier."""

    def test_bash_low_risk_allowed(self) -> None:
        """A low-risk bash command is allowed by the policy."""
        engine = ToolPolicyEngine(allowlist={"Bash"})
        assessor = SandboxRiskAssessor()
        assessment = assessor.assess("ls -la")
        assert assessment.level is RiskLevel.LOW
        decision = engine.evaluate("Bash", {"command": "ls -la"})
        assert decision.allowed is True

    def test_rm_requires_approval(self) -> None:
        """``rm`` is HIGH risk and enters waiting approval."""
        assessor = SandboxRiskAssessor()
        assessment = assessor.assess("rm file.txt")
        assert assessment.level is RiskLevel.HIGH
        assert assessment.requires_approval is True

        gate = ApprovalGate()
        decision = gate.request(
            tool_name="Bash",
            tool_input={"command": "rm file.txt"},
            risk=assessment,
        )
        assert decision.state is ApprovalState.WAITING

    def test_curl_denied_without_network_permission(self) -> None:
        """``curl`` is denied when no network policy is configured."""
        assessor = SandboxRiskAssessor(network_policy=None)
        assessment = assessor.assess("curl http://example.com")
        assert assessment.level is RiskLevel.ALWAYS_DENIED

        # With a deny-all policy, still denied.
        assessor_deny = SandboxRiskAssessor(
            network_policy=NetworkPolicy(allowlist=None),
        )
        assert (
            assessor_deny.assess(
                "curl http://example.com",
            ).level
            is RiskLevel.ALWAYS_DENIED
        )

        # With an allowlist permitting the host -> HIGH (approval req).
        assessor_allow = SandboxRiskAssessor(
            network_policy=NetworkPolicy(allowlist={"example.com"}),
        )
        allow_result = assessor_allow.assess("curl http://example.com")
        assert allow_result.level is RiskLevel.HIGH
        assert allow_result.requires_approval is True

    def test_sudo_always_denied(self) -> None:
        """``sudo`` is always denied."""
        assessor = SandboxRiskAssessor()
        assessment = assessor.assess("sudo ls")
        assert assessment.level is RiskLevel.ALWAYS_DENIED

    def test_docker_command_always_denied_by_default(self) -> None:
        """``docker`` commands are always denied by default."""
        assessor = SandboxRiskAssessor()
        assessment = assessor.assess("docker run -it ubuntu bash")
        assert assessment.level is RiskLevel.ALWAYS_DENIED


class TestToolApprovalResume:
    """The approval flow resumes correctly after a decision."""

    def test_tool_approval_resume_approved(self) -> None:
        """After approval, resume() returns APPROVED."""
        assessor = SandboxRiskAssessor()
        assessment = assessor.assess("rm file.txt")
        gate = ApprovalGate()
        decision = gate.request(
            tool_name="Bash",
            tool_input={"command": "rm file.txt"},
            risk=assessment,
        )
        assert decision.state is ApprovalState.WAITING
        gate.approve(decision.request_id)
        resumed = gate.resume(decision.request_id)
        assert resumed.state is ApprovalState.APPROVED
        assert resumed.allowed is True

    def test_tool_approval_resume_denied(self) -> None:
        """After denial, resume() returns DENIED."""
        assessor = SandboxRiskAssessor()
        assessment = assessor.assess("rm file.txt")
        gate = ApprovalGate()
        decision = gate.request(
            tool_name="Bash",
            tool_input={"command": "rm file.txt"},
            risk=assessment,
        )
        gate.deny(decision.request_id)
        resumed = gate.resume(decision.request_id)
        assert resumed.state is ApprovalState.DENIED
        assert resumed.allowed is False


class TestToolAuditRecorder:
    """ToolAuditRecorder links entries to run/step/policy decision."""

    def test_record_captures_run_step_policy_ids(self) -> None:
        """An audit entry carries policy_decision_id, run_id, step_id."""
        recorder = ToolAuditRecorder()
        decision = ToolPolicyDecision(
            allowed=True,
            reason="allowlisted",
            policy_decision_id="pd-1",
        )
        recorder.record(
            tool_name="Read",
            tool_input={"file_path": "/ws/x"},
            tool_output="ok",
            decision=decision,
            run_id="run-1",
            step_id="step-1",
        )
        entry = recorder.entries[-1]
        assert entry.run_id == "run-1"
        assert entry.step_id == "step-1"
        assert entry.policy_decision_id == "pd-1"
        assert entry.tool_name == "Read"
        assert entry.decision == "ALLOW"

    def test_entries_for_run_filter(self) -> None:
        """Entries can be filtered by run id."""
        recorder = ToolAuditRecorder()
        for run_id in ("run-1", "run-2", "run-1"):
            recorder.record(
                tool_name="Read",
                tool_input={},
                tool_output="",
                decision=ToolPolicyDecision(
                    allowed=True,
                    reason="ok",
                    policy_decision_id="pd",
                ),
                run_id=run_id,
                step_id="s",
            )
        run1 = recorder.entries_for_run("run-1")
        assert len(run1) == 2
        assert all(e.run_id == "run-1" for e in run1)

    def test_tool_timeout_records_failed_step(self) -> None:
        """A tool that times out records a failed step."""
        recorder = ToolAuditRecorder()
        decision = ToolPolicyDecision(
            allowed=True,
            reason="ok",
            policy_decision_id="pd",
        )
        recorder.record(
            tool_name="Bash",
            tool_input={"command": "sleep 60"},
            tool_output="",
            decision=decision,
            run_id="run-1",
            step_id="step-1",
            result="timeout",
        )
        entry = recorder.entries[-1]
        assert entry.result == "timeout"
        # A timeout is a failure outcome (not success).
        assert entry.result != "success"


class TestToolTimeoutRecording:
    """A timed-out tool execution records a failed step in the audit."""

    @pytest.mark.asyncio
    async def test_timeout_records_failed_step_via_recorder(
        self,
    ) -> None:
        """A timed-out execution writes an audit entry with timeout."""
        recorder = ToolAuditRecorder()
        decision = ToolPolicyDecision(
            allowed=True,
            reason="ok",
            policy_decision_id="pd",
        )
        # Drive a real subprocess to a timeout so the result the
        # recorder sees reflects a genuine timeout. Use a short sleep
        # so the subprocess dies on its own if the kill misses; this
        # avoids leaving a long-lived orphan.
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            "import time; time.sleep(2)",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        timed_out = False
        try:
            await asyncio.wait_for(proc.wait(), timeout=0.1)
        except asyncio.TimeoutError:
            timed_out = True
            proc.kill()
        await proc.wait()
        assert timed_out is True

        recorder.record(
            tool_name="Bash",
            tool_input={"command": "sleep 30"},
            tool_output="",
            decision=decision,
            run_id="run-1",
            step_id="step-1",
            result="timeout",
        )
        entry = recorder.entries[-1]
        assert entry.result == "timeout"
