# -*- coding: utf-8 -*-
"""RunService - manages the lifecycle of RunRecord and RunStepRecord.

This is the single entry point for creating runs, recording steps, and
marking terminal states. The gateway and ChatService use it so that
every execution has a durable run id, step ids, and observable
terminal state.

The service does not execute the agent - that is ChatService's job.
This service only tracks the *governance state* (run/step records)
around the execution.
"""
from __future__ import annotations

from typing import Any

from ..storage import StorageBase
from ..storage._model import (
    RunError,
    RunRecord,
    RunStatus,
    RunStepRecord,
    StepStatus,
    StepType,
)


class RunService:
    """Create and manage RunRecord / RunStepRecord lifecycle.

    Args:
        storage (`StorageBase`): The storage backend for run/step
            persistence.
    """

    def __init__(self, storage: StorageBase) -> None:
        """Initialize the run service.

        Args:
            storage (`StorageBase`): The storage backend.
        """
        self._storage = storage

    async def create_run(
        self,
        tenant_id: str,
        user_id: str,
        agent_id: str,
        session_id: str,
        protocol: str,
        idempotency_key: str | None = None,
        trace_id: str | None = None,
        parent_run_id: str | None = None,
        plan: dict[str, Any] | None = None,
    ) -> RunRecord:
        """Create a new run record, or return an existing one by idempotency key.

        Args:
            tenant_id (`str`): Owning tenant.
            user_id (`str`): Owning user.
            agent_id (`str`): The agent id.
            session_id (`str`): The session id.
            protocol (`str`): Source protocol.
            idempotency_key (`str | None`): Client idempotency key.
                When provided and a run with this key already exists in
                the tenant, the existing run is returned.
            trace_id (`str | None`): Explicit trace id. Auto-generated
                when omitted.
            parent_run_id (`str | None`): Parent run id for sub-runs.
            plan (`dict[str, Any] | None`): Serialized execution plan.

        Returns:
            `RunRecord`: The created or existing run.
        """
        if idempotency_key is not None:
            existing = await self._storage.get_run_by_idempotency_key(
                tenant_id,
                idempotency_key,
            )
            if existing is not None:
                return existing

        run = RunRecord(
            tenant_id=tenant_id,
            user_id=user_id,
            agent_id=agent_id,
            session_id=session_id,
            protocol=protocol,
            idempotency_key=idempotency_key,
            parent_run_id=parent_run_id,
            plan=plan,
        )
        if trace_id is not None:
            run.trace_id = trace_id
        await self._storage.upsert_run(run)
        return run

    async def record_step(
        self,
        run_id: str,
        step_type: StepType,
        input_data: dict[str, Any] | None = None,
        policy_decision_id: str | None = None,
    ) -> RunStepRecord:
        """Create and persist a new step for a run.

        Args:
            run_id (`str`): The parent run id.
            step_type (`StepType`): The step kind.
            input_data (`dict[str, Any] | None`): Step input payload.
            policy_decision_id (`str | None`): Linked policy decision.

        Returns:
            `RunStepRecord`: The created step (in ``created`` status).
        """
        run = await self._storage.get_run(run_id)
        if run is None:
            raise ValueError(f"Run {run_id!r} not found")
        step = RunStepRecord(
            run_id=run_id,
            tenant_id=run.tenant_id,
            session_id=run.session_id,
            type=step_type,
            input=input_data,
            policy_decision_id=policy_decision_id,
        )
        await self._storage.upsert_run_step(step)
        return step

    async def mark_running(self, run_id: str) -> bool:
        """Transition a run to ``running``.

        Args:
            run_id (`str`): The run id.

        Returns:
            `bool`: ``True`` if the transition was applied.
        """
        run = await self._storage.get_run(run_id)
        if run is None:
            return False
        if run.transition_to(RunStatus.RUNNING):
            await self._storage.upsert_run(run)
            return True
        return False

    async def mark_succeeded(self, run_id: str) -> bool:
        """Transition a run to ``succeeded`` (terminal).

        Args:
            run_id (`str`): The run id.

        Returns:
            `bool`: ``True`` if the transition was applied.
        """
        run = await self._storage.get_run(run_id)
        if run is None:
            return False
        if run.transition_to(RunStatus.SUCCEEDED):
            await self._storage.upsert_run(run)
            return True
        return False

    async def mark_failed(
        self,
        run_id: str,
        code: str,
        message: str,
        failed_step_id: str | None = None,
    ) -> bool:
        """Transition a run to ``failed`` (terminal) with an error.

        Args:
            run_id (`str`): The run id.
            code (`str`): Machine-readable error code.
            message (`str`): Human-readable error message.
            failed_step_id (`str | None`): The step id where the error
                originated.

        Returns:
            `bool`: ``True`` if the transition was applied.
        """
        run = await self._storage.get_run(run_id)
        if run is None:
            return False
        error = RunError(
            code=code,
            message=message,
            failed_step_id=failed_step_id,
        )
        if run.fail(error):
            await self._storage.upsert_run(run)
            return True
        return False

    async def mark_cancelled(self, run_id: str) -> bool:
        """Transition a run through ``cancelling`` to ``cancelled``.

        Args:
            run_id (`str`): The run id.

        Returns:
            `bool`: ``True`` if the run reached ``cancelled``.
        """
        run = await self._storage.get_run(run_id)
        if run is None:
            return False
        # Try cancelling first; if already running, go through cancelling.
        if run.status == RunStatus.RUNNING:
            run.transition_to(RunStatus.CANCELLING)
        run.transition_to(RunStatus.CANCELLED)
        await self._storage.upsert_run(run)
        return run.status == RunStatus.CANCELLED

    async def mark_expired(self, run_id: str) -> bool:
        """Transition a run to ``expired`` (terminal).

        Args:
            run_id (`str`): The run id.

        Returns:
            `bool`: ``True`` if the transition was applied.
        """
        run = await self._storage.get_run(run_id)
        if run is None:
            return False
        if run.transition_to(RunStatus.EXPIRED):
            await self._storage.upsert_run(run)
            return True
        return False

    async def get_run(self, run_id: str) -> RunRecord | None:
        """Fetch a run by id.

        Args:
            run_id (`str`): The run id.

        Returns:
            `RunRecord | None`: The run, or ``None``.
        """
        return await self._storage.get_run(run_id)

    async def list_steps(self, run_id: str) -> list[RunStepRecord]:
        """List all steps for a run.

        Args:
            run_id (`str`): The run id.

        Returns:
            `list[RunStepRecord]`: All steps in creation order.
        """
        return await self._storage.list_run_steps(run_id)
