# -*- coding: utf-8 -*-
"""Sandbox-aware risk assessment for commands.

A :class:`SandboxRiskAssessor` wraps the tool-level
:class:`RiskClassifier` and returns the same
:class:`RiskAssessment` shape so callers can route the decision
through the :class:`ApprovalGate` without caring which layer
produced it.

The sandbox layer additionally guarantees:

- ``sudo`` is always denied (never approved).
- ``docker`` is denied by default (never auto-approved).
- ``rm`` requires approval.
- ``curl`` / ``wget`` require both network permission and approval.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from xruntime._runtime._tools._risk_classifier import (
    RiskAssessment,
    RiskClassifier,
    RiskLevel,
)

if TYPE_CHECKING:
    from xruntime._runtime._sandbox._network import NetworkPolicy


class SandboxRiskAssessor:
    """Risk assessor bound to the sandbox policy.

    Args:
        network_policy (`NetworkPolicy | None`): The egress policy.
            When ``None``, networked commands are always denied.
    """

    def __init__(
        self,
        network_policy: NetworkPolicy | None = None,
    ) -> None:
        """Initialize the assessor."""
        self._classifier = RiskClassifier(network_policy=network_policy)

    def assess(self, command: str) -> RiskAssessment:
        """Assess the risk of a command.

        Args:
            command (`str`): The raw command string.

        Returns:
            `RiskAssessment`: The classification result.
        """
        return self._classifier.classify(command)
