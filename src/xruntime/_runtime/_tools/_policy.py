# -*- coding: utf-8 -*-
"""Tool policy engine - default-deny gate with redaction.

A :class:`ToolPolicyEngine` enforces a default-deny stance on tool
invocations: a tool not on the allowlist is rejected unless the
allowlist is the wildcard ``{"*"}``. A denylist always wins over the
allowlist.

The engine also applies secret redaction to tool inputs and outputs
*before* they are written to the audit trail or persisted in the
agent context. Redaction uses the same rule set as the redaction
middleware so secrets never reach the audit log.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable

from xruntime._runtime._middleware._redaction import (
    RedactionRule,
    redact_text,
)


@dataclass
class ToolPolicyDecision:
    """Result of evaluating a tool invocation.

    Attributes:
        allowed (`bool`): Whether the invocation may proceed.
        reason (`str`): Human-readable reason.
        policy_decision_id (`str`): Unique id linking the decision to
            audit entries and run/step records.
        tool_name (`str`): The tool that was evaluated.
        tool_input (`dict[str, Any]`): The (un-redacted) tool input.
    """

    allowed: bool
    reason: str = ""
    policy_decision_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    tool_name: str = ""
    tool_input: dict[str, Any] = field(default_factory=dict)

    @property
    def decision(self) -> str:
        """The audit-friendly decision label."""
        return "ALLOW" if self.allowed else "DENY"


def _normalize_tools(tools: Iterable[str] | None) -> frozenset[str]:
    """Normalize a tool iterable to a frozenset of trimmed names.

    Args:
        tools (`Iterable[str] | None`): Tool names.

    Returns:
        `frozenset[str]`: Trimmed, lowercased names.
    """
    if tools is None:
        return frozenset()
    return frozenset(
        t.strip() for t in tools if isinstance(t, str) and t.strip()
    )


class ToolPolicyEngine:
    """Default-deny tool policy with allow/deny lists.

    Args:
        allowlist (`Iterable[str] | None`): Tool names that are
            allowed. ``None`` means default deny everything. The
            special wildcard ``"*"`` allows any tool not on the
            denylist.
        denylist (`Iterable[str] | None`): Tool names that are
            always denied regardless of the allowlist.
        redaction_rules (`list[RedactionRule] | None`): Rules used
            to redact tool input/output. ``None`` uses the default
            secret-redaction rules.
    """

    def __init__(
        self,
        allowlist: Iterable[str] | None = None,
        denylist: Iterable[str] | None = None,
        redaction_rules: list[RedactionRule] | None = None,
    ) -> None:
        """Initialize the engine."""
        self._allow = _normalize_tools(allowlist)
        self._deny = _normalize_tools(denylist)
        if redaction_rules is not None:
            self._redaction_rules = redaction_rules
        else:
            from xruntime._runtime._middleware._redaction import (
                _default_rules,
            )

            self._redaction_rules = _default_rules()

    @property
    def allowlist(self) -> frozenset[str]:
        """The configured allowlist."""
        return self._allow

    @property
    def denylist(self) -> frozenset[str]:
        """The configured denylist."""
        return self._deny

    def evaluate(
        self,
        tool_name: str,
        tool_input: dict[str, Any],
    ) -> ToolPolicyDecision:
        """Evaluate whether a tool invocation is allowed.

        Args:
            tool_name (`str`): The tool name.
            tool_input (`dict[str, Any]`): The tool input arguments.

        Returns:
            `ToolPolicyDecision`: The decision. Default-deny: unknown
            tools are denied unless ``"*"`` is on the allowlist.
        """
        name = (tool_name or "").strip()
        if name in self._deny:
            return ToolPolicyDecision(
                allowed=False,
                reason=f"tool '{name}' is on the denylist",
                tool_name=name,
                tool_input=tool_input,
            )
        if not self._allow:
            return ToolPolicyDecision(
                allowed=False,
                reason=(
                    "tool policy default-deny: no allowlist configured"
                ),
                tool_name=name,
                tool_input=tool_input,
            )
        if "*" in self._allow:
            return ToolPolicyDecision(
                allowed=True,
                reason="allowlisted by wildcard",
                tool_name=name,
                tool_input=tool_input,
            )
        if name in self._allow:
            return ToolPolicyDecision(
                allowed=True,
                reason=f"tool '{name}' is allowlisted",
                tool_name=name,
                tool_input=tool_input,
            )
        return ToolPolicyDecision(
            allowed=False,
            reason=(
                f"tool '{name}' is not in the allowlist "
                f"(default deny)"
            ),
            tool_name=name,
            tool_input=tool_input,
        )

    def redact_input(
        self,
        tool_name: str,
        tool_input: dict[str, Any],
    ) -> dict[str, Any]:
        """Redact secrets from a tool input dict.

        Recursively redacts string values inside dicts and lists.
        Non-string values are passed through unchanged.

        Args:
            tool_name (`str`): The tool name (unused for now; reserved
                for tool-specific rules).
            tool_input (`dict[str, Any]`): The tool input.

        Returns:
            `dict[str, Any]`: A redacted copy safe to audit.
        """
        del tool_name
        return self._redact_value(tool_input)  # type: ignore[return-value]

    def redact_output(
        self,
        tool_name: str,
        tool_output: Any,
    ) -> Any:
        """Redact secrets from a tool output.

        Args:
            tool_name (`str`): The tool name (reserved).
            tool_output (`Any`): The tool output (string, dict, list).

        Returns:
            `Any`: A redacted copy safe to persist in the agent context.
        """
        del tool_name
        return self._redact_value(tool_output)

    def _redact_value(self, value: Any) -> Any:
        """Recursively redact secrets from a value.

        Args:
            value (`Any`): The value to redact.

        Returns:
            `Any`: A redacted representation.
        """
        if isinstance(value, str):
            return redact_text(value, self._redaction_rules)
        if isinstance(value, dict):
            return {k: self._redact_value(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self._redact_value(v) for v in value]
        if isinstance(value, tuple):
            return tuple(self._redact_value(v) for v in value)
        return value
