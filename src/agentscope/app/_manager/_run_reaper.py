# -*- coding: utf-8 -*-
"""RunReaper - expires stale running runs.

A background task that periodically scans for runs stuck in ``running``
or ``waiting_*`` status beyond a configured TTL and transitions them
to ``expired``. This prevents zombie runs from holding session locks
or inflating the active-run count.

The reaper is designed to be started/stopped by the app lifespan. It
runs a single async loop that sleeps for ``interval_seconds`` between
sweeps.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any

from ..storage import StorageBase
from ..storage._model import RunRecord, RunStatus

_log = logging.getLogger("agentscope.app.run_reaper")


class RunReaper:
    """Expire stale running runs.

    Args:
        storage (`StorageBase`): The storage backend.
        max_run_age_seconds (`int`): Maximum age in seconds for a
            non-terminal run before it is expired.
        interval_seconds (`int`): Sweep interval in seconds.
    """

    def __init__(
        self,
        storage: StorageBase,
        max_run_age_seconds: int = 3600,
        interval_seconds: int = 60,
    ) -> None:
        """Initialize the reaper.

        Args:
            storage (`StorageBase`): The storage backend.
            max_run_age_seconds (`int`): Max age before expiry.
            interval_seconds (`int`): Sweep interval.
        """
        self._storage = storage
        self._max_age = timedelta(seconds=max_run_age_seconds)
        self._interval = interval_seconds
        self._task: asyncio.Task | None = None
        self._stopped = asyncio.Event()

    async def start(self) -> None:
        """Start the background sweep loop."""
        if self._task is not None:
            return
        self._stopped.clear()
        self._task = asyncio.create_task(
            self._loop(),
            name="run-reaper",
        )

    async def stop(self) -> None:
        """Stop the background sweep loop."""
        self._stopped.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        """The sweep loop."""
        while not self._stopped.is_set():
            try:
                await self.sweep_once()
            except Exception:  # noqa: BLE001
                _log.exception("Run reaper sweep failed")
            try:
                await asyncio.wait_for(
                    self._stopped.wait(),
                    timeout=self._interval,
                )
            except asyncio.TimeoutError:
                pass

    async def sweep_once(self) -> int:
        """Run one sweep, expiring stale runs.

        Returns:
            `int`: Number of runs expired in this sweep.
        """
        cutoff = datetime.now() - self._max_age
        expired_count = 0
        # The reaper needs to enumerate all tenants' runs. In a
        # single-tenant deployment, the tenant id is "default". For
        # multi-tenant deployments, a tenant registry would be iterated;
        # here we keep it simple and scan the default tenant.
        for tenant_id in ("default",):
            try:
                runs = await self._storage.list_runs(
                    tenant_id,
                    limit=500,
                )
            except Exception:  # noqa: BLE001
                continue
            for run in runs:
                if self._is_stale(run, cutoff):
                    if run.transition_to(RunStatus.EXPIRED):
                        await self._storage.upsert_run(run)
                        expired_count += 1
                        _log.info(
                            "Expired stale run %s (status=%s, age=%s)",
                            run.id,
                            run.status,
                            datetime.now() - run.created_at,
                        )
        return expired_count

    def _is_stale(self, run: RunRecord, cutoff: datetime) -> bool:
        """Check if a run is stale (non-terminal and older than cutoff).

        Args:
            run (`RunRecord`): The run to check.
            cutoff (`datetime`): The cutoff timestamp.

        Returns:
            `bool`: ``True`` if the run is stale.
        """
        if run.status in (
            RunStatus.SUCCEEDED,
            RunStatus.FAILED,
            RunStatus.CANCELLED,
            RunStatus.EXPIRED,
        ):
            return False
        return run.created_at < cutoff
