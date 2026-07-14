# -*- coding: utf-8 -*-
"""Tests for SandboxPolicy - composite filesystem + network policy.

SandboxPolicy ties together the FilesystemGuard and NetworkPolicy into
a single default-deny boundary. It delegates path checks to the guard
and egress checks to the network policy.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from xruntime._runtime._sandbox._policy import SandboxPolicy


@pytest.fixture()
def policy(tmp_path: Path) -> SandboxPolicy:
    """A SandboxPolicy with a workspace and a small egress allowlist."""
    root = tmp_path / "ws"
    root.mkdir()
    (root / "file.txt").write_text("ok")
    return SandboxPolicy(
        workspace_root=root,
        network_allowlist={"pypi.org"},
    )


class TestSandboxPolicy:
    """SandboxPolicy composes filesystem and network guards."""

    def test_path_check_delegates_to_filesystem_guard(
        self, policy: SandboxPolicy, tmp_path: Path
    ) -> None:
        """Path traversal is denied via the composed filesystem guard."""
        root = policy._fs._root  # noqa: SLF001
        target = root / ".." / ".." / "etc" / "passwd"
        check = policy.check_path(target)
        assert check.allowed is False

    def test_path_check_allows_inside_workspace(
        self, policy: SandboxPolicy
    ) -> None:
        """A path inside the workspace is allowed."""
        root = policy._fs._root  # noqa: SLF001
        check = policy.check_path(root / "file.txt")
        assert check.allowed is True

    def test_egress_check_delegates_to_network_policy(
        self, policy: SandboxPolicy
    ) -> None:
        """Egress to an allowlisted domain is allowed."""
        check = policy.check_egress("pypi.org")
        assert check.allowed is True

    def test_egress_check_denies_non_allowlisted(
        self, policy: SandboxPolicy
    ) -> None:
        """Egress to a non-allowlisted domain is denied."""
        check = policy.check_egress("evil.example.com")
        assert check.allowed is False

    def test_egress_check_blocks_metadata_ip(self, policy: SandboxPolicy) -> None:
        """The metadata IP is blocked by the composed network policy."""
        check = policy.check_egress("169.254.169.254")
        assert check.allowed is False

    def test_default_deny_when_no_allowlist(self, tmp_path: Path) -> None:
        """With no network allowlist, all egress is denied."""
        root = tmp_path / "ws"
        root.mkdir()
        pol = SandboxPolicy(workspace_root=root, network_allowlist=None)
        assert pol.check_egress("example.com").allowed is False
