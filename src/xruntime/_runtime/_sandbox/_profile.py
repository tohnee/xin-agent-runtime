# -*- coding: utf-8 -*-
"""Sandbox profile - hardening baseline for the execution container.

A :class:`SandboxProfile` captures the security-relevant knobs that
must be applied to every sandboxed execution: rootless docker, CPU
and memory limits, read-only rootfs, and the absolute prohibition on
mounting the host docker socket.

The profile is a pure data object: it surfaces a :meth:`to_docker_args`
helper so callers can build a ``docker run`` invocation without
re-implementing the hardening rules in each call site.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SandboxProfile:
    """Hardening profile for a sandboxed execution.

    Attributes:
        rootless (`bool`): Whether to run rootless (no privileged
            user inside the container). Defaults to ``True``.
        cpu_quota (`float | None`): CPU quota in cores (e.g. ``1.5``
            means at most 1.5 cores). ``None`` leaves the host
            default.
        memory_limit_mb (`int | None`): Memory limit in megabytes.
            ``None`` leaves the host default.
        read_only_rootfs (`bool`): Whether the container rootfs is
            mounted read-only. Defaults to ``False``; set to ``True``
            for jobs that only need to read inputs.
        mount_docker_socket (`bool`): Whether to bind-mount the host
            docker socket. Always ``False`` - mounting the docker
            socket grants full host-equivalent privilege and is never
            safe in a multi-tenant sandbox.
        network_allowlist (`tuple[str, ...] | None`): Domains allowed
            for egress. ``None`` means deny all network. Carried here
            so the profile can be the single source of truth.
    """

    rootless: bool = True
    cpu_quota: float | None = None
    memory_limit_mb: int | None = None
    read_only_rootfs: bool = False
    mount_docker_socket: bool = False
    network_allowlist: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        """Validate invariants after construction.

        The docker socket must never be mounted; this is a hard
        security invariant enforced at construction so a caller cannot
        accidentally enable it.
        """
        if self.mount_docker_socket:
            raise ValueError(
                "mount_docker_socket must be False: mounting the "
                "host docker socket grants full host privilege and "
                "is never safe in a multi-tenant sandbox",
            )
        if self.cpu_quota is not None and self.cpu_quota <= 0:
            raise ValueError(
                f"cpu_quota must be positive, got {self.cpu_quota}",
            )
        if (
            self.memory_limit_mb is not None
            and self.memory_limit_mb <= 0
        ):
            raise ValueError(
                f"memory_limit_mb must be positive, "
                f"got {self.memory_limit_mb}",
            )

    def to_docker_args(self) -> list[str]:
        """Render the profile as a list of ``docker run`` flags.

        Returns:
            `list[str]`: Flags suitable for splicing into a
            ``docker run`` invocation. Never includes
            ``-v /var/run/docker.sock`` regardless of profile settings.
        """
        args: list[str] = []
        if self.read_only_rootfs:
            args.append("--read-only")
        if self.cpu_quota is not None:
            args.append(f"--cpus={self.cpu_quota}")
        if self.memory_limit_mb is not None:
            args.append(f"--memory={self.memory_limit_mb}m")
        # ``--security-opt=no-new-privileges`` prevents privilege
        # escalation inside the container regardless of rootless mode.
        args.append("--security-opt=no-new-privileges")
        if self.rootless:
            args.append("--user=nobody")
        return args
