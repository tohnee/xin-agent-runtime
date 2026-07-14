# -*- coding: utf-8 -*-
"""Tests for RiskClassifier - bash command risk classification.

Classifies commands into LOW / MEDIUM / HIGH / ALWAYS_DENIED risk
levels. High-risk commands require approval; always-denied commands
can never run.
"""
from __future__ import annotations

import pytest

from xruntime._runtime._sandbox._network import NetworkPolicy
from xruntime._runtime._tools._risk_classifier import (
    RiskAssessment,
    RiskClassifier,
    RiskLevel,
)


class TestRiskClassifier:
    """RiskClassifier categorizes bash commands by risk level."""

    @pytest.mark.parametrize(
        "cmd",
        [
            "ls",
            "ls -la",
            "cat file.txt",
            "echo hello",
            "pwd",
            "grep pattern file",
            "find . -name '*.py'",
        ],
    )
    def test_bash_low_risk_allowed(self, cmd: str) -> None:
        """Read-only commands are classified as LOW risk."""
        classifier = RiskClassifier()
        result = classifier.classify(cmd)
        assert isinstance(result, RiskAssessment)
        assert result.level is RiskLevel.LOW
        assert result.requires_approval is False

    def test_rm_requires_approval(self) -> None:
        """``rm`` is HIGH risk and requires approval."""
        classifier = RiskClassifier()
        result = classifier.classify("rm file.txt")
        assert result.level is RiskLevel.HIGH
        assert result.requires_approval is True

    def test_sudo_always_denied(self) -> None:
        """``sudo`` is ALWAYS_DENIED regardless of arguments."""
        classifier = RiskClassifier()
        result = classifier.classify("sudo ls")
        assert result.level is RiskLevel.ALWAYS_DENIED
        assert result.requires_approval is False

    def test_curl_denied_without_network(self) -> None:
        """``curl`` is denied when no network policy allows the host."""
        # Without a network policy -> always denied.
        no_net = RiskClassifier(network_policy=None)
        result = no_net.classify("curl http://example.com")
        assert result.level is RiskLevel.ALWAYS_DENIED

        # With a deny-all policy -> still denied.
        deny_all = RiskClassifier(
            network_policy=NetworkPolicy(allowlist=None)
        )
        assert (
            deny_all.classify("curl http://example.com").level
            is RiskLevel.ALWAYS_DENIED
        )

        # With a policy that allows the host -> HIGH risk (requires approval).
        allow = RiskClassifier(
            network_policy=NetworkPolicy(allowlist={"example.com"})
        )
        allowed_result = allow.classify("curl http://example.com")
        assert allowed_result.level is RiskLevel.HIGH
        assert allowed_result.requires_approval is True

    def test_docker_command_always_denied(self) -> None:
        """``docker`` commands are ALWAYS_DENIED."""
        classifier = RiskClassifier()
        result = classifier.classify("docker run -it ubuntu bash")
        assert result.level is RiskLevel.ALWAYS_DENIED

    @pytest.mark.parametrize(
        "cmd",
        [
            "mkdir newdir",
            "touch file.txt",
            "cp a.txt b.txt",
        ],
    )
    def test_medium_risk_commands(self, cmd: str) -> None:
        """Write-within-workspace commands are MEDIUM risk."""
        classifier = RiskClassifier()
        result = classifier.classify(cmd)
        assert result.level is RiskLevel.MEDIUM

    def test_chmod_777_is_high_risk(self) -> None:
        """``chmod 777`` is HIGH risk (overly permissive)."""
        classifier = RiskClassifier()
        result = classifier.classify("chmod 777 file.txt")
        assert result.level is RiskLevel.HIGH
        assert result.requires_approval is True

    def test_chained_privileged_command_always_denied(self) -> None:
        """Commands chained with ``&&`` to privileged ops are denied."""
        classifier = RiskClassifier()
        result = classifier.classify("ls && sudo rm -rf /")
        assert result.level is RiskLevel.ALWAYS_DENIED

    def test_wget_denied_without_network(self) -> None:
        """``wget`` is denied when network is not allowed."""
        no_net = RiskClassifier(network_policy=None)
        result = no_net.classify("wget http://example.com/file")
        assert result.level is RiskLevel.ALWAYS_DENIED
