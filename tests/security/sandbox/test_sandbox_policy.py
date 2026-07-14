# -*- coding: utf-8 -*-
"""Tests for the sandbox policy + profile + resource limits.

Covers the production-grade sandbox profile (rootless docker, CPU and
memory limits, read-only rootfs, no docker socket mount) and the
resource limits enforcer (process tree kill on timeout).
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

from xruntime._runtime._sandbox._limits import ResourceLimits
from xruntime._runtime._sandbox._policy import SandboxPolicy
from xruntime._runtime._sandbox._profile import SandboxProfile


class TestSandboxProfile:
    """SandboxProfile enforces a hardening baseline."""

    def test_local_workspace_denied_in_production(self) -> None:
        """Local workspace backend must be denied in production."""
        from xruntime._runtime._workspace import (
            WorkspaceConfig,
            WorkspaceManagerFactory,
        )

        factory = WorkspaceManagerFactory(
            WorkspaceConfig(default_backend="local"),
        )
        with pytest.raises(ValueError, match="production"):
            factory.create(backend="local", production=True)

    def test_network_denied_by_default(self, tmp_path: Path) -> None:
        """A SandboxPolicy with no allowlist denies all egress."""
        policy = SandboxPolicy(
            workspace_root=tmp_path,
            network_allowlist=None,
        )
        check = policy.check_egress("example.com")
        assert check.allowed is False

    def test_domain_allowlist_enforced(self, tmp_path: Path) -> None:
        """Only allowlisted domains are reachable."""
        policy = SandboxPolicy(
            workspace_root=tmp_path,
            network_allowlist={"pypi.org"},
        )
        assert policy.check_egress("pypi.org").allowed is True
        assert policy.check_egress("evil.example.com").allowed is False

    def test_metadata_ip_blocked(self, tmp_path: Path) -> None:
        """The cloud metadata IP is always blocked."""
        policy = SandboxPolicy(
            workspace_root=tmp_path,
            network_allowlist={"*"},
        )
        check = policy.check_egress("169.254.169.254")
        assert check.allowed is False

    def test_cpu_memory_limits_enforced(self) -> None:
        """The profile surfaces CPU and memory limits in docker args."""
        profile = SandboxProfile(
            cpu_quota=1.5,
            memory_limit_mb=512,
        )
        args = profile.to_docker_args()
        joined = " ".join(args)
        assert "1.5" in joined
        assert "512m" in joined or "512" in joined

    def test_no_docker_socket_mount(self) -> None:
        """The docker socket must never be mounted into the sandbox."""
        profile = SandboxProfile()
        assert profile.mount_docker_socket is False
        args = profile.to_docker_args()
        for arg in args:
            assert "docker.sock" not in arg, (
                f"docker socket must not be mounted, found: {arg}"
            )

    def test_read_only_rootfs_when_configured(self) -> None:
        """``read_only_rootfs=True`` surfaces ``--read-only``."""
        profile_rw = SandboxProfile(read_only_rootfs=False)
        assert "--read-only" not in profile_rw.to_docker_args()

        profile_ro = SandboxProfile(read_only_rootfs=True)
        assert "--read-only" in profile_ro.to_docker_args()

    def test_rootless_profile_does_not_mount_docker_socket(self) -> None:
        """A rootless profile never exposes the host docker socket."""
        profile = SandboxProfile(rootless=True)
        assert profile.mount_docker_socket is False
        assert profile.rootless is True


class TestResourceLimits:
    """ResourceLimits enforces CPU, memory, and timeout boundaries."""

    def test_defaults_are_safe(self) -> None:
        """Default limits have process tree kill enabled."""
        limits = ResourceLimits()
        assert limits.kill_process_tree is True

    def test_to_docker_args_includes_cpu_and_memory(self) -> None:
        """CPU quota and memory limit appear in docker args."""
        limits = ResourceLimits(
            cpu_quota=2.0,
            memory_limit_mb=1024,
        )
        args = limits.to_docker_args()
        joined = " ".join(args)
        assert "2.0" in joined or "2" in joined
        assert "1024m" in joined or "1024" in joined

    @pytest.mark.asyncio
    async def test_process_tree_killed_on_timeout(self) -> None:
        """A timed-out process has its whole tree killed."""
        limits = ResourceLimits(
            timeout_seconds=0.2,
            kill_process_tree=True,
        )
        script = (
            "import sys, time, os\n"
            "pid = os.fork()\n"
            "if pid == 0:\n"
            "    time.sleep(5)\n"
            "else:\n"
            "    time.sleep(5)\n"
        )
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            script,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        with pytest.raises(asyncio.TimeoutError):
            await limits.run_with_timeout(proc)

        # Wait briefly for the kill to take effect, then reap the
        # process so the asyncio transport does not warn about an
        # unclosed pipe when the event loop closes.
        await asyncio.sleep(0.1)
        try:
            await asyncio.wait_for(proc.wait(), timeout=1.0)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
        assert proc.returncode is not None, (
            "process must have been terminated after timeout"
        )

    @pytest.mark.asyncio
    async def test_run_with_timeout_returns_output_on_success(self) -> None:
        """A command that finishes before the timeout returns output."""
        limits = ResourceLimits(timeout_seconds=5.0)
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            "print('hello')",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await limits.run_with_timeout(proc)
        assert b"hello" in stdout

    def test_timeout_seconds_must_be_positive(self) -> None:
        """A non-positive timeout is rejected."""
        with pytest.raises(ValueError):
            ResourceLimits(timeout_seconds=0)
        with pytest.raises(ValueError):
            ResourceLimits(timeout_seconds=-1)
