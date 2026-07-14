# -*- coding: utf-8 -*-
"""Risk classifier for bash commands.

Classifies bash commands into risk levels to drive the approval gate:

- LOW: read-only commands (ls, cat, echo, pwd, grep, find). No
  approval needed.
- MEDIUM: writes within the workspace (mkdir, touch, cp). No
  approval needed in accept-edits mode.
- HIGH: potentially destructive or networked commands (rm, curl,
  wget, chmod 777). Require explicit approval.
- ALWAYS_DENIED: commands that can never run (sudo, docker, or
  ``&&``-chained commands reaching privileged ops).
"""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING
from urllib.parse import urlparse

if TYPE_CHECKING:
    from xruntime._runtime._sandbox._network import NetworkPolicy


class RiskLevel(Enum):
    """Risk level of a tool invocation.

    Attributes:
        LOW: Read-only command; no approval needed.
        MEDIUM: Write within workspace; no approval needed.
        HIGH: Potentially destructive; requires explicit approval.
        ALWAYS_DENIED: Can never run regardless of approval.
    """

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    ALWAYS_DENIED = "always_denied"


@dataclass
class RiskAssessment:
    """Result of classifying a command's risk.

    Attributes:
        level (`RiskLevel`): The risk level.
        reason (`str | None`): Human-readable explanation.
        requires_approval (`bool`): Whether the approval gate must
            prompt the user before executing.
        requires_network (`bool`): Whether the command needs network
            egress (curl, wget).
    """

    level: RiskLevel
    reason: str | None = None
    requires_approval: bool = False
    requires_network: bool = False


# Read-only commands - LOW risk.
_LOW_RISK_COMMANDS: frozenset[str] = frozenset(
    {
        "ls",
        "cat",
        "echo",
        "pwd",
        "grep",
        "find",
        "head",
        "tail",
        "wc",
        "which",
        "whoami",
        "date",
        "true",
        "false",
    }
)

# Write-within-workspace commands - MEDIUM risk.
_MEDIUM_RISK_COMMANDS: frozenset[str] = frozenset(
    {
        "mkdir",
        "touch",
        "cp",
        "mv",
        "ln",
        "sed",
    }
)

# Commands that require network egress.
_NETWORK_COMMANDS: frozenset[str] = frozenset(
    {"curl", "wget", "nc", "ssh", "scp"}
)

# Commands that are always denied - never allowed regardless of approval.
_ALWAYS_DENIED_COMMANDS: frozenset[str] = frozenset(
    {
        "sudo",
        "docker",
        "podman",
        "su",
        "kill",
        "killall",
        "shutdown",
        "reboot",
        "dd",
        "mkfs",
        "fdisk",
    }
)

# Privileged ops that escalate ``&&``-chained commands to ALWAYS_DENIED.
_PRIVILEGED_OPS: frozenset[str] = _ALWAYS_DENIED_COMMANDS | {
    "rm",
    "chmod",
    "chown",
}

# Pattern to extract the hostname from curl/wget arguments.
_URL_PATTERN = re.compile(r"https?://([^/\s:]+)")


class RiskClassifier:
    """Classifies bash commands by risk level.

    Args:
        network_policy (`NetworkPolicy | None`): The egress policy used
            to decide whether networked commands (curl, wget) are
            allowed. When ``None``, networked commands are always denied.
    """

    def __init__(
        self,
        network_policy: NetworkPolicy | None = None,
    ) -> None:
        """Initialize the classifier."""
        self._network_policy = network_policy

    def classify(self, command: str) -> RiskAssessment:
        """Classify a bash command.

        Args:
            command (`str`): The raw bash command string.

        Returns:
            `RiskAssessment`: The classification result.
        """
        command = command.strip()
        if not command:
            return RiskAssessment(
                level=RiskLevel.LOW,
                reason="empty command",
            )

        # Parse the first command token to determine the base command.
        first_cmd, segments = self._parse_commands(command)

        # Check for &&-chaining to privileged ops.
        all_cmds = [first_cmd] + [s[0] for s in segments if s]
        if any(cmd in _PRIVILEGED_OPS for cmd in all_cmds):
            if any(cmd in _ALWAYS_DENIED_COMMANDS for cmd in all_cmds):
                return RiskAssessment(
                    level=RiskLevel.ALWAYS_DENIED,
                    reason="command chains to a privileged/always-denied op",
                )
            # rm/chmod chained - still requires approval, high risk.
            return RiskAssessment(
                level=RiskLevel.HIGH,
                requires_approval=True,
                reason="command chains to a privileged op",
            )

        # Single command classification.
        return self._classify_single(first_cmd, command)

    @staticmethod
    def _parse_commands(
        command: str,
    ) -> tuple[str, list[list[str]]]:
        """Split a command string on ``&&`` and parse tokens.

        Args:
            command (`str`): The raw command string.

        Returns:
            `tuple[str, list[list[str]]]`: The first segment's command
            name and the list of token lists for each ``&&`` segment.
        """
        try:
            tokens = shlex.split(command)
        except ValueError:
            tokens = command.split()
        if not tokens:
            return "", []
        first_cmd = tokens[0]
        segments_raw = re.split(r"\s*&&\s*", command)
        segments: list[list[str]] = []
        for seg in segments_raw[1:]:
            try:
                seg_tokens = shlex.split(seg)
            except ValueError:
                seg_tokens = seg.split()
            if seg_tokens:
                segments.append(seg_tokens)
        return first_cmd, segments

    def _classify_single(
        self,
        cmd: str,
        full_command: str,
    ) -> RiskAssessment:
        """Classify a single (non-chained) command.

        Args:
            cmd (`str`): The command name (first token).
            full_command (`str`): The full command string.

        Returns:
            `RiskAssessment`: The classification result.
        """
        # Always-denied commands.
        if cmd in _ALWAYS_DENIED_COMMANDS:
            return RiskAssessment(
                level=RiskLevel.ALWAYS_DENIED,
                reason=f"command '{cmd}' is always denied",
            )

        # rm is high risk.
        if cmd == "rm":
            return RiskAssessment(
                level=RiskLevel.HIGH,
                requires_approval=True,
                reason="rm is destructive",
            )

        # chmod 777 / chmod -R 777 is high risk.
        if cmd == "chmod" and "777" in full_command:
            return RiskAssessment(
                level=RiskLevel.HIGH,
                requires_approval=True,
                reason="chmod 777 is overly permissive",
            )
        if cmd == "chmod":
            return RiskAssessment(
                level=RiskLevel.MEDIUM,
                reason="chmod within workspace",
            )

        # chown is high risk.
        if cmd == "chown":
            return RiskAssessment(
                level=RiskLevel.HIGH,
                requires_approval=True,
                reason="chown changes ownership",
            )

        # Network commands.
        if cmd in _NETWORK_COMMANDS:
            return self._classify_network(cmd, full_command)

        # Low risk (read-only).
        if cmd in _LOW_RISK_COMMANDS:
            return RiskAssessment(
                level=RiskLevel.LOW,
                reason="read-only command",
            )

        # Medium risk (workspace writes).
        if cmd in _MEDIUM_RISK_COMMANDS:
            return RiskAssessment(
                level=RiskLevel.MEDIUM,
                reason="workspace write command",
            )

        # Unknown command - default to HIGH risk.
        return RiskAssessment(
            level=RiskLevel.HIGH,
            requires_approval=True,
            reason=f"unknown command '{cmd}' requires approval",
        )

    def _classify_network(
        self,
        cmd: str,
        full_command: str,
    ) -> RiskAssessment:
        """Classify a networked command (curl, wget).

        Args:
            cmd (`str`): The command name.
            full_command (`str`): The full command string.

        Returns:
            `RiskAssessment`: The classification result.
        """
        host = self._extract_host(full_command)
        if self._network_policy is None:
            return RiskAssessment(
                level=RiskLevel.ALWAYS_DENIED,
                requires_network=True,
                reason=(
                    f"command '{cmd}' requires network egress "
                    "but no network policy is configured"
                ),
            )
        if host is not None:
            check = self._network_policy.check_egress(host)
            if not check.allowed:
                return RiskAssessment(
                    level=RiskLevel.ALWAYS_DENIED,
                    requires_network=True,
                    reason=(
                        f"command '{cmd}' targets blocked host "
                        f"'{host}': {check.reason}"
                    ),
                )
        return RiskAssessment(
            level=RiskLevel.HIGH,
            requires_approval=True,
            requires_network=True,
            reason=f"command '{cmd}' requires network and approval",
        )

    @staticmethod
    def _extract_host(command: str) -> str | None:
        """Extract the target hostname from a curl/wget command.

        Args:
            command (`str`): The full command string.

        Returns:
            `str | None`: The hostname, or None if not found.
        """
        match = _URL_PATTERN.search(command)
        if match:
            return match.group(1)
        # wget without explicit URL - return None (undetermined host).
        return None
