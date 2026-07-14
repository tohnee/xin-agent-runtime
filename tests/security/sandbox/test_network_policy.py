# -*- coding: utf-8 -*-
"""Tests for NetworkPolicy - default-deny egress with allowlist.

Covers default deny, allowlist-based allow, and cloud metadata IP
blocking (169.254.169.254).
"""
from __future__ import annotations

import pytest

from xruntime._runtime._sandbox._network import (
    NetworkCheck,
    NetworkPolicy,
)


class TestNetworkPolicy:
    """NetworkPolicy denies egress by default."""

    def test_network_default_deny(self) -> None:
        """With no allowlist, all egress is denied."""
        policy = NetworkPolicy(allowlist=None)
        check = policy.check_egress("example.com")
        assert isinstance(check, NetworkCheck)
        assert check.allowed is False
        assert "deny" in check.reason.lower() or "allowlist" in check.reason.lower()

    def test_network_allowlist_allows_domain(self) -> None:
        """A domain in the allowlist is allowed."""
        policy = NetworkPolicy(allowlist={"pypi.org", "files.pythonhosted.org"})
        assert policy.check_egress("pypi.org").allowed is True
        assert policy.check_egress("files.pythonhosted.org").allowed is True
        # A domain not in the allowlist is still denied.
        assert policy.check_egress("evil.example.com").allowed is False

    def test_network_blocks_metadata_ip(self) -> None:
        """The cloud metadata IP 169.254.169.254 is always denied.

        Even when the policy has a broad allowlist (``*``), the metadata
        IP must be blocked to prevent SSRF-driven credential theft.
        """
        policy = NetworkPolicy(allowlist={"*"})
        check = policy.check_egress("169.254.169.254")
        assert check.allowed is False
        assert (
            "metadata" in check.reason.lower()
            or "blocked" in check.reason.lower()
        )

    def test_network_metadata_ip_denied_even_in_explicit_allowlist(
        self,
    ) -> None:
        """Even if 169.254.169.254 is explicitly allowlisted, it is denied."""
        policy = NetworkPolicy(allowlist={"169.254.169.254"})
        check = policy.check_egress("169.254.169.254")
        assert check.allowed is False

    def test_network_wildcard_subdomain_allowed(self) -> None:
        """Wildcard allowlist entries match subdomains."""
        policy = NetworkPolicy(allowlist={"*.pypi.org"})
        assert policy.check_egress("files.pythonhosted.pypi.org").allowed is True
        assert policy.check_egress("pypi.org").allowed is False
