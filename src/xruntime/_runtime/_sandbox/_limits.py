# -*- coding: utf-8 -*-
"""Resource limits - CPU, memory, and timeout enforcement.

A :class:`ResourceLimits` captures the resource caps applied to a
single tool execution: CPU quota, memory cap, and a wall-clock
timeout. When the timeout fires the entire process tree is killed
(by default) so a misbehaving child cannot outlive its parent and
continue consuming resources.
"""
from __future__ import annotations

import asyncio
import os
import signal
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class ResourceLimits:
    """Resource caps for a single execution.

    Attributes:
        cpu_quota (`float | None`): CPU quota in cores. ``None`` leaves
            the host default.
        memory_limit_mb (`int | None`): Memory cap in megabytes.
            ``None`` leaves the host default.
        timeout_seconds (`float | None`): Wall-clock timeout. When
            ``None`` no timeout is enforced. Must be positive when
            set.
        kill_process_tree (`bool`): Whether to kill the whole
            process tree on timeout. Defaults to ``True`` so a child
            cannot outlive its parent.
    """

    cpu_quota: float | None = None
    memory_limit_mb: int | None = None
    timeout_seconds: float | None = None
    kill_process_tree: bool = True

    def __post_init__(self) -> None:
        """Validate the limits."""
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
        if self.timeout_seconds is not None and self.timeout_seconds <= 0:
            raise ValueError(
                f"timeout_seconds must be positive, "
                f"got {self.timeout_seconds}",
            )

    def to_docker_args(self) -> list[str]:
        """Render the limits as ``docker run`` flags.

        Returns:
            `list[str]`: Flags for ``docker run``. ``--pids-limit`` is
            included to bound the process tree size, complementing
            ``kill_process_tree`` on timeout.
        """
        args: list[str] = []
        if self.cpu_quota is not None:
            args.append(f"--cpus={self.cpu_quota}")
        if self.memory_limit_mb is not None:
            args.append(f"--memory={self.memory_limit_mb}m")
        # A bounded PID limit prevents a runaway process from
        # spawning an unbounded tree.
        args.append("--pids-limit=512")
        return args

    async def run_with_timeout(
        self,
        process: asyncio.subprocess.Process,
    ) -> tuple[bytes, bytes]:
        """Run a subprocess under the timeout and tree-kill policy.

        On timeout the entire process tree is killed (when
        ``kill_process_tree`` is ``True``); otherwise only the parent
        process is terminated. The caller is expected to have already
        spawned the process; this method only owns the wait/kill
        lifecycle.

        Args:
            process (`asyncio.subprocess.Process`): The process to
                wait on. Must have been created with PIPE for stdout
                and stderr if the caller wants the captured output.

        Returns:
            `tuple[bytes, bytes]`: ``(stdout, stderr)`` captured from
            the process.

        Raises:
            `asyncio.TimeoutError`: If the process does not finish
                within ``timeout_seconds``.
        """
        if self.timeout_seconds is None:
            return await process.communicate()

        try:
            stdout, stderr = await asyncio.wait_for(
                process.communicate(),
                timeout=self.timeout_seconds,
            )
        except asyncio.TimeoutError:
            self._kill_tree(process)
            # Reap the process and close the transport so asyncio does
            # not emit an "Event loop is closed" warning when the
            # process object is later garbage-collected.
            try:
                await process.wait()
            except Exception:  # pragma: no cover - best-effort
                pass
            self._close_transport(process)
            raise
        return stdout, stderr

    @staticmethod
    def _close_transport(process: asyncio.subprocess.Process) -> None:
        """Close the subprocess transport if one is attached.

        Args:
            process (`asyncio.subprocess.Process`): The process.
        """
        transport = getattr(process, "_transport", None)
        if transport is None:
            return
        close = getattr(transport, "close", None)
        if callable(close):
            try:
                close()
            except Exception:  # pragma: no cover - best-effort
                pass

    def _kill_tree(self, process: asyncio.subprocess.Process) -> None:
        """Kill the process tree rooted at ``process``.

        Falls back to a single kill on platforms where process-tree
        discovery is unavailable. Idempotent: a process that has
        already exited is silently ignored.

        Args:
            process (`asyncio.subprocess.Process`): The root process.
        """
        if not self.kill_process_tree:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            return

        pids = self._collect_tree(process.pid)
        # Kill children first, then the parent, so a child cannot
        # be reparented and escape.
        for pid in reversed(pids):
            self._signal_pid(pid, signal.SIGKILL)

    @staticmethod
    def _collect_tree(root_pid: int) -> list[int]:
        """Collect PIDs in the process tree rooted at ``root_pid``.

        Uses ``/proc`` on Linux to walk children. On non-Linux
        platforms, returns just the root pid so the caller still
        kills the parent.

        Args:
            root_pid (`int`): The root process id.

        Returns:
            `list[int]`: PIDs in pre-order (parent before children).
        """
        if not os.path.exists("/proc"):
            return [root_pid]

        children: dict[int, list[int]] = {}
        try:
            for entry in os.listdir("/proc"):
                if not entry.isdigit():
                    continue
                pid = int(entry)
                stat_path = f"/proc/{pid}/stat"
                try:
                    with open(stat_path, "r", encoding="utf-8") as f:
                        stat = f.read()
                except (FileNotFoundError, ProcessLookupError):
                    continue
                # /proc/<pid>/stat is space-separated; the 4th field
                # is the parent pid. Fields 2 (comm) may contain
                # spaces, so we parse defensively by finding the
                # closing paren first.
                close = stat.rfind(")")
                if close == -1:
                    continue
                rest = stat[close + 1 :].split()
                if len(rest) < 2:
                    continue
                try:
                    ppid = int(rest[1])
                except ValueError:
                    continue
                children.setdefault(ppid, []).append(pid)
        except OSError:
            return [root_pid]

        ordered: list[int] = []
        stack: list[int] = [root_pid]
        while stack:
            pid = stack.pop()
            ordered.append(pid)
            stack.extend(children.get(pid, []))
        return ordered

    @staticmethod
    def _signal_pid(pid: int, sig: int) -> None:
        """Send ``sig`` to ``pid``; ignore if already gone.

        Args:
            pid (`int`): Target process id.
            sig (`int`): Signal number.
        """
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError):
            pass


def iter_tree_pids(root_pid: int) -> Iterable[int]:
    """Yield PIDs in the process tree rooted at ``root_pid``.

    Args:
        root_pid (`int`): The root process id.

    Returns:
        `Iterable[int]`: PIDs in pre-order (parent before children).
    """
    return collect_tree_pids(root_pid)


def collect_tree_pids(root_pid: int) -> list[int]:
    """Collect PIDs in the process tree rooted at ``root_pid``.

    Uses ``/proc`` on Linux to walk children. On non-Linux platforms,
    returns just the root pid so the caller still kills the parent.

    Args:
        root_pid (`int`): The root process id.

    Returns:
        `list[int]`: PIDs in pre-order (parent before children).
    """
    return ResourceLimits._collect_tree(root_pid)
