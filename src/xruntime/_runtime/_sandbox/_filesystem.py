# -*- coding: utf-8 -*-
"""Filesystem guard - default-deny path validation for a workspace.

Validates that requested paths stay within the workspace boundary and
do not touch sensitive locations (secrets, system files). Uses
``Path.resolve()`` to follow symlinks and ``is_relative_to()`` to
verify the resolved path remains inside the workspace root.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class PathCheck:
    """Result of a filesystem path check.

    Attributes:
        allowed (`bool`): Whether the path access is allowed.
        reason (`str | None`): Human-readable reason when denied.
    """

    allowed: bool
    reason: str | None = None


# Sensitive file names - always denied regardless of location.
_SENSITIVE_FILE_NAMES: frozenset[str] = frozenset(
    {
        ".env",
        ".envrc",
        ".env.local",
        ".env.production",
        ".env.production.local",
        ".env.development",
        ".env.development.local",
        ".env.test",
        ".env.test.local",
        ".env.staging",
        ".gitconfig",
        ".gitmodules",
        ".netrc",
        ".npmrc",
        ".pypirc",
        ".bashrc",
        ".bash_profile",
        ".zshrc",
        ".zprofile",
        ".profile",
        "id_rsa",
        "id_ed25519",
        "authorized_keys",
    }
)

# Sensitive directory parts - any path containing these is denied.
_SENSITIVE_DIR_PARTS: frozenset[str] = frozenset(
    {
        ".ssh",
        ".gnupg",
        ".aws",
        ".docker",
    }
)

# Absolute path prefixes that are always denied (system files).
_SENSITIVE_ABS_PREFIXES: tuple[str, ...] = (
    "/proc",
    "/sys",
    "/dev",
    "/etc/passwd",
    "/etc/shadow",
    "/etc/sudoers",
)


class FilesystemGuard:
    """Default-deny filesystem guard for a workspace root.

    Validates that requested paths stay within the workspace boundary
    and do not touch sensitive locations (secrets, system files).
    """

    def __init__(self, workspace_root: Path | str) -> None:
        """Initialize the guard.

        Args:
            workspace_root (`pathlib.Path | str`): The absolute path of
                the workspace root.
        """
        self._root = Path(workspace_root).expanduser().resolve(strict=False)

    def check(
        self,
        path: Path | str,
        *,
        write: bool = False,
    ) -> PathCheck:
        """Check whether a path access is allowed.

        Args:
            path (`pathlib.Path | str`): The path to validate.
            write (`bool`): Whether this is a write operation.

        Returns:
            `PathCheck`: The validation result.
        """
        del write
        raw = Path(path).expanduser()

        # 1. Sensitive path check (string-level, before resolution).
        sensitive = self._check_sensitive(raw)
        if sensitive is not None:
            return PathCheck(allowed=False, reason=sensitive)

        # 2. Resolve following symlinks; verify it stays in workspace.
        resolved = raw.resolve(strict=False)
        try:
            inside = resolved.is_relative_to(self._root)
        except ValueError:
            # is_relative_to may raise on different drives.
            inside = False

        if not inside:
            if raw.is_symlink():
                return PathCheck(
                    allowed=False,
                    reason="symlink escapes workspace boundary",
                )
            return PathCheck(
                allowed=False,
                reason=(
                    "path is outside workspace boundary "
                    "(path traversal or absolute escape)"
                ),
            )
        return PathCheck(allowed=True)

    @staticmethod
    def _check_sensitive(path: Path) -> str | None:
        """Return a denial reason if the path touches a sensitive location.

        Args:
            path (`pathlib.Path`): The (expanded) path to check.

        Returns:
            `str | None`: Denial reason, or None if not sensitive.
        """
        path_str = str(path)
        for prefix in _SENSITIVE_ABS_PREFIXES:
            if path_str == prefix or path_str.startswith(prefix + "/"):
                return f"sensitive system path: {prefix}"

        name = path.name
        if name in _SENSITIVE_FILE_NAMES or (
            name.startswith(".env") and "." in name[4:]
        ):
            return f"sensitive file: {name}"

        for part in path.parts:
            if part in _SENSITIVE_DIR_PARTS:
                return f"sensitive directory: {part}"

        return None
