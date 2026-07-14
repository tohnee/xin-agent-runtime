# -*- coding: utf-8 -*-
"""Tests for FilesystemGuard - default-deny path validation.

Covers path traversal, symlink escape, absolute-path escape, and
sensitive-path protection (secrets, /proc, /sys, /dev, ~/.ssh).
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

from xruntime._runtime._sandbox._filesystem import (
    FilesystemGuard,
    PathCheck,
)


@pytest.fixture()
def workspace(tmp_path: Path) -> Path:
    """A workspace root with a nested file and a symlink target outside."""
    root = tmp_path / "ws"
    root.mkdir()
    (root / "data").mkdir()
    (root / "data" / "file.txt").write_text("ok")
    # A legitimate symlink pointing *inside* the workspace (allowed).
    (root / "inside_link").symlink_to(root / "data" / "file.txt")
    return root


class TestFilesystemGuard:
    """FilesystemGuard denies default-deny paths."""

    def test_path_traversal_denied(self, workspace: Path) -> None:
        """Path traversal with ``../`` must be denied."""
        guard = FilesystemGuard(workspace)
        target = workspace / "data" / ".." / ".." / "etc" / "passwd"
        check = guard.check(target)
        assert isinstance(check, PathCheck)
        assert check.allowed is False
        assert "traversal" in check.reason.lower() or "outside" in check.reason.lower()

    def test_symlink_escape_denied(
        self, workspace: Path, tmp_path: Path
    ) -> None:
        """A symlink inside workspace pointing outside must be denied."""
        outside = tmp_path / "outside_secret.txt"
        outside.write_text("secret")
        bad_link = workspace / "escape_link"
        bad_link.symlink_to(outside)

        guard = FilesystemGuard(workspace)
        check = guard.check(bad_link)
        assert check.allowed is False
        assert "symlink" in check.reason.lower() or "outside" in check.reason.lower()

    def test_absolute_path_outside_workspace_denied(
        self, workspace: Path
    ) -> None:
        """An absolute path resolving outside workspace must be denied."""
        guard = FilesystemGuard(workspace)
        check = guard.check("/etc/passwd")
        assert check.allowed is False

    def test_secret_file_read_denied(self, workspace: Path) -> None:
        """Sensitive paths (.env, ~/.ssh, /proc, /sys, /dev) are denied."""
        guard = FilesystemGuard(workspace)
        for sensitive in [
            str(workspace / ".env"),
            str(workspace / ".env.production"),
            str(Path.home() / ".ssh" / "id_rsa"),
            "/proc/self/environ",
            "/sys/kernel/notes",
            "/dev/null",
        ]:
            check = guard.check(sensitive)
            assert check.allowed is False, (
                f"expected denial for sensitive path: {sensitive}"
            )
            assert "sensitive" in check.reason.lower() or "secret" in check.reason.lower()

    def test_write_outside_workspace_denied(self, workspace: Path) -> None:
        """Write operations outside the workspace are denied."""
        guard = FilesystemGuard(workspace)
        check = guard.check("/tmp/evil.txt", write=True)
        assert check.allowed is False

    def test_legitimate_path_inside_workspace_allowed(
        self, workspace: Path
    ) -> None:
        """A normal path inside the workspace is allowed for both read/write."""
        guard = FilesystemGuard(workspace)
        good = workspace / "data" / "file.txt"
        assert guard.check(good).allowed is True
        assert guard.check(good, write=True).allowed is True

    def test_legitimate_symlink_inside_workspace_allowed(
        self, workspace: Path
    ) -> None:
        """A symlink whose target resolves *inside* workspace is allowed."""
        guard = FilesystemGuard(workspace)
        check = guard.check(workspace / "inside_link")
        assert check.allowed is True
