# -*- coding: utf-8 -*-
"""Acceptance test: network egress default deny.

A tool that attempts outbound network access is denied by default.
Once an allowlist is configured for a single domain, only that domain
is reachable; all others remain denied.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from xruntime._runtime._sandbox._network import NetworkPolicy
from xruntime._runtime._sandbox._policy import SandboxPolicy


class TestNetworkDefaultDeny:
    """Network egress defaults to deny."""

    def test_network_tool_denied_by_default(self, tmp_path: Path) -> None:
        """A network egress attempt with no allowlist is denied."""
        policy = SandboxPolicy(
            workspace_root=tmp_path,
            network_allowlist=None,
        )
        check = policy.check_egress("example.com")
        assert check.allowed is False

    def test_allowlist_for_one_domain_succeeds(
        self, tmp_path: Path
    ) -> None:
        """Only the allowlisted domain is reachable; others denied."""
        policy = SandboxPolicy(
            workspace_root=tmp_path,
            network_allowlist={"pypi.org"},
        )
        assert policy.check_egress("pypi.org").allowed is True
        # A different domain is still denied.
        assert policy.check_egress("evil.example.com").allowed is False

    def test_metadata_ip_blocked_even_with_wildcard(
        self, tmp_path: Path
    ) -> None:
        """The cloud metadata IP is blocked even with a wildcard."""
        policy = SandboxPolicy(
            workspace_root=tmp_path,
            network_allowlist={"*"},
        )
        assert policy.check_egress("169.254.169.254").allowed is False

    def test_network_policy_object_default_deny(self) -> None:
        """A bare NetworkPolicy defaults to deny."""
        policy = NetworkPolicy(allowlist=None)
        assert policy.check_egress("anyhost.com").allowed is False
