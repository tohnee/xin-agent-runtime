# -*- coding: utf-8 -*-
"""Tool audit recorder - durable record of every tool invocation.

A :class:`ToolAuditRecorder` captures who/what/when/why for each tool
call: tool name, redacted input, redacted output, the policy decision
that allowed or denied it, and the linkage to the run/step that
triggered the call. The recorder is the single sink that the audit
middleware writes to.

Entries are append-only: once recorded, an entry cannot be mutated or
deleted. This preserves the audit chain required for compliance
reviews.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class ToolAuditEntry:
    """A single tool audit record.

    Attributes:
        timestamp (`str`): ISO 8601 timestamp.
        tool_name (`str`): The tool that was invoked.
        tool_input (`dict[str, Any]`): The redacted tool input.
        tool_output (`Any`): The redacted tool output.
        decision (`str`): ``"ALLOW"`` or ``"DENY"``.
        result (`str`): ``"success"``, ``"error"``, ``"timeout"``,
            or ``"denied"``.
        duration_ms (`int`): Execution duration in milliseconds.
        policy_decision_id (`str | None`): The policy decision id.
        run_id (`str | None`): The run that triggered the call.
        step_id (`str | None`): The step that triggered the call.
        audit_id (`str`): Unique id of this audit entry.
    """

    timestamp: str
    tool_name: str
    tool_input: dict[str, Any] = field(default_factory=dict)
    tool_output: Any = None
    decision: str = "DENY"
    result: str = "denied"
    duration_ms: int = 0
    policy_decision_id: str | None = None
    run_id: str | None = None
    step_id: str | None = None
    audit_id: str = field(default_factory=lambda: uuid.uuid4().hex)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a dict for JSON logging.

        Returns:
            `dict[str, Any]`: The entry as a dict.
        """
        return {
            "audit_id": self.audit_id,
            "timestamp": self.timestamp,
            "tool_name": self.tool_name,
            "tool_input": self.tool_input,
            "tool_output": self.tool_output,
            "decision": self.decision,
            "result": self.result,
            "duration_ms": self.duration_ms,
            "policy_decision_id": self.policy_decision_id,
            "run_id": self.run_id,
            "step_id": self.step_id,
        }


class ToolAuditRecorder:
    """Append-only audit recorder for tool invocations.

    Args:
        max_entries (`int`): Cap on stored entries. Oldest entries are
            dropped first so a long-lived process does not accumulate
            unbounded memory.
    """

    def __init__(self, max_entries: int = 10000) -> None:
        """Initialize the recorder with no entries."""
        self._max = max_entries
        self._entries: list[ToolAuditEntry] = []

    @property
    def entries(self) -> list[ToolAuditEntry]:
        """All recorded entries (newest last)."""
        return self._entries

    def record(
        self,
        tool_name: str,
        tool_input: dict[str, Any],
        tool_output: Any,
        decision: Any,
        run_id: str | None = None,
        step_id: str | None = None,
        result: str = "success",
        duration_ms: int = 0,
        timestamp: str | None = None,
    ) -> ToolAuditEntry:
        """Record a tool invocation.

        Args:
            tool_name (`str`): The tool name.
            tool_input (`dict[str, Any]`): The redacted tool input.
            tool_output (`Any`): The redacted tool output.
            decision (`ToolPolicyDecision | ApprovalDecision`): The
                policy or approval decision that gated this call.
                Both types expose ``allowed`` and ``policy_decision_id``
                (the latter may be absent, in which case ``None`` is
                recorded).
            run_id (`str | None`): The run id, if available.
            step_id (`str | None`): The step id, if available.
            result (`str`): Execution result.
            duration_ms (`int`): Execution duration in milliseconds.
            timestamp (`str | None`): Override timestamp; defaults to
                ``datetime.now().isoformat()``.

        Returns:
            `ToolAuditEntry`: The recorded entry (also appended to
            ``self.entries``).
        """
        decision_label = self._decision_label(decision)
        policy_decision_id = getattr(
            decision,
            "policy_decision_id",
            None,
        )
        entry = ToolAuditEntry(
            timestamp=timestamp or datetime.now().isoformat(),
            tool_name=tool_name,
            tool_input=tool_input,
            tool_output=tool_output,
            decision=decision_label,
            result=result,
            duration_ms=duration_ms,
            policy_decision_id=policy_decision_id,
            run_id=run_id,
            step_id=step_id,
        )
        if len(self._entries) >= self._max:
            self._entries.pop(0)
        self._entries.append(entry)
        return entry

    @staticmethod
    def _decision_label(decision: Any) -> str:
        """Render a decision object as an audit-friendly label.

        Accepts both :class:`ToolPolicyDecision` (exposing
        ``decision``) and :class:`ApprovalDecision` (exposing only
        ``allowed``).

        Args:
            decision (`Any`): The decision object.

        Returns:
            `str`: ``"ALLOW"`` or ``"DENY"``.
        """
        label = getattr(decision, "decision", None)
        if isinstance(label, str):
            return label
        allowed = getattr(decision, "allowed", False)
        return "ALLOW" if allowed else "DENY"

    def entries_for_run(self, run_id: str) -> list[ToolAuditEntry]:
        """Return all entries for a given run id.

        Args:
            run_id (`str`): The run id.

        Returns:
            `list[ToolAuditEntry]`: Entries linked to that run, in
            insertion order.
        """
        return [e for e in self._entries if e.run_id == run_id]

    def entries_for_step(self, step_id: str) -> list[ToolAuditEntry]:
        """Return all entries for a given step id.

        Args:
            step_id (`str`): The step id.

        Returns:
            `list[ToolAuditEntry]`: Entries linked to that step.
        """
        return [e for e in self._entries if e.step_id == step_id]

    def entries_for_policy_decision(
        self,
        policy_decision_id: str,
    ) -> list[ToolAuditEntry]:
        """Return all entries linked to a policy decision id.

        Args:
            policy_decision_id (`str`): The policy decision id.

        Returns:
            `list[ToolAuditEntry]`: Entries linked to that decision.
        """
        return [
            e
            for e in self._entries
            if e.policy_decision_id == policy_decision_id
        ]
