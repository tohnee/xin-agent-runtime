# -*- coding: utf-8 -*-
"""Sandbox policy - composite default-deny boundary.

Ties together the :class:`FilesystemGuard` and :class:`NetworkPolicy`
into a single default-deny boundary. Path access is delegated to the
filesystem guard; network egress is delegated to the network policy.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterable

from xruntime._runtime._sandbox._filesystem import FilesystemGuard, PathCheck
from xruntime._runtime._sandbox._network import NetworkCheck, NetworkPolicy


class SandboxPolicy:
    """Composite sandbox policy (filesystem + network).

    Args:
        workspace_root (`pathlib.Path | str`): The workspace root
            bound to the filesystem guard.
        network_allowlist (`Iterable[str] | None`): Domains allowed for
            egress. ``None`` means deny all network.
    """

    def __init__(
        self,
        workspace_root: Path | str,
        network_allowlist: Iterable[str] | None,
    ) -> None:
        """Initialize the policy."""
        self._fs = FilesystemGuard(workspace_root)
        self._net = NetworkPolicy(allowlist=network_allowlist)

    def check_path(
        self,
        path: Path | str,
        *,
        write: bool = False,
    ) -> PathCheck:
        """Check a filesystem path against the guard.

        Args:
            path (`pathlib.Path | str`): The path to validate.
            write (`bool`): Whether this is a write operation.

        Returns:
            `PathCheck`: The validation result.
        """
        return self._fs.check(path, write=write)

    def check_egress(self, host: str) -> NetworkCheck:
        """Check network egress against the policy.

        Args:
            host (`str`): The target hostname or IP.

        Returns:
            `NetworkCheck`: The validation result.
        """
        return self._net.check_egress(host)

    @property
    def filesystem(self) -> FilesystemGuard:
        """The underlying filesystem guard."""
        return self._fs

    @property
    def network(self) -> NetworkPolicy:
        """The underlying network policy."""
        return self._net
