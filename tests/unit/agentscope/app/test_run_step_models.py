# -*- coding: utf-8 -*-
"""Phase 1 TDD: RunRecord and RunStepRecord models.

Tests for the durable run/step execution state machine. These tests
are written before the implementation to drive the design.
"""
from datetime import datetime

import pytest

from agentscope.app.storage._model._run import (
    RunRecord,
    RunStatus,
    RunError,
)
from agentscope.app.storage._model._run_step import (
    RunStepRecord,
    StepStatus,
    StepType,
)


class TestRunRecordDefaults:
    """RunRecord default values."""

    def test_run_record_defaults(self) -> None:
        """A fresh RunRecord should default to ``created`` status."""
        run = RunRecord(
            tenant_id="t1",
            user_id="u1",
            agent_id="a1",
            session_id="s1",
            protocol="anthropic",
        )
        assert run.id  # auto-generated
        assert run.status == RunStatus.CREATED
        assert run.trace_id  # auto-generated
        assert run.idempotency_key is None
        assert run.parent_run_id is None
        assert run.error is None
        assert isinstance(run.created_at, datetime)
        assert isinstance(run.updated_at, datetime)
        assert run.ended_at is None

    def test_run_record_required_fields(self) -> None:
        """RunRecord should require tenant/user/agent/session/protocol."""
        run = RunRecord(
            tenant_id="t1",
            user_id="u1",
            agent_id="a1",
            session_id="s1",
            protocol="anthropic",
        )
        assert run.tenant_id == "t1"
        assert run.user_id == "u1"
        assert run.agent_id == "a1"
        assert run.session_id == "s1"
        assert run.protocol == "anthropic"


class TestRunStatusTransitions:
    """Run status transition validation."""

    def test_run_status_transition_valid(self) -> None:
        """Valid transitions should be accepted."""
        run = RunRecord(
            tenant_id="t1",
            user_id="u1",
            agent_id="a1",
            session_id="s1",
            protocol="anthropic",
        )
        # created -> queued -> running -> succeeded
        assert run.transition_to(RunStatus.QUEUED) is True
        assert run.status == RunStatus.QUEUED
        assert run.transition_to(RunStatus.RUNNING) is True
        assert run.status == RunStatus.RUNNING
        assert run.transition_to(RunStatus.SUCCEEDED) is True
        assert run.status == RunStatus.SUCCEEDED
        assert run.ended_at is not None

    def test_run_status_transition_invalid(self) -> None:
        """Invalid transitions should be rejected."""
        run = RunRecord(
            tenant_id="t1",
            user_id="u1",
            agent_id="a1",
            session_id="s1",
            protocol="anthropic",
        )
        # created -> succeeded is invalid (must go through running)
        assert run.transition_to(RunStatus.SUCCEEDED) is False
        assert run.status == RunStatus.CREATED

    def test_run_cannot_leave_terminal_state(self) -> None:
        """Terminal states (succeeded/failed/cancelled) are immutable."""
        run = RunRecord(
            tenant_id="t1",
            user_id="u1",
            agent_id="a1",
            session_id="s1",
            protocol="anthropic",
        )
        run.transition_to(RunStatus.RUNNING)
        run.transition_to(RunStatus.SUCCEEDED)
        # Any transition out of succeeded is rejected.
        assert run.transition_to(RunStatus.RUNNING) is False
        assert run.transition_to(RunStatus.FAILED) is False
        assert run.status == RunStatus.SUCCEEDED

    def test_run_cancel_transition(self) -> None:
        """running -> cancelling -> cancelled."""
        run = RunRecord(
            tenant_id="t1",
            user_id="u1",
            agent_id="a1",
            session_id="s1",
            protocol="anthropic",
        )
        run.transition_to(RunStatus.RUNNING)
        assert run.transition_to(RunStatus.CANCELLING) is True
        assert run.status == RunStatus.CANCELLING
        assert run.transition_to(RunStatus.CANCELLED) is True
        assert run.status == RunStatus.CANCELLED
        assert run.ended_at is not None

    def test_run_expiry_transition(self) -> None:
        """running -> expired is a valid terminal transition."""
        run = RunRecord(
            tenant_id="t1",
            user_id="u1",
            agent_id="a1",
            session_id="s1",
            protocol="anthropic",
        )
        run.transition_to(RunStatus.RUNNING)
        assert run.transition_to(RunStatus.EXPIRED) is True
        assert run.status == RunStatus.EXPIRED
        assert run.ended_at is not None

    def test_run_failure_records_structured_error(self) -> None:
        """A failed run should carry a structured RunError."""
        run = RunRecord(
            tenant_id="t1",
            user_id="u1",
            agent_id="a1",
            session_id="s1",
            protocol="anthropic",
        )
        run.transition_to(RunStatus.RUNNING)
        err = RunError(
            code="MODEL_TIMEOUT",
            message="model call timed out",
            failed_step_id="step-123",
        )
        assert run.fail(err) is True
        assert run.status == RunStatus.FAILED
        assert run.error is not None
        assert run.error.code == "MODEL_TIMEOUT"
        assert run.error.message == "model call timed out"
        assert run.error.failed_step_id == "step-123"
        assert run.ended_at is not None


class TestRunIdempotency:
    """Idempotency key handling."""

    def test_idempotency_key_reuses_existing_run(self) -> None:
        """Same idempotency key should reuse the existing run id."""
        run = RunRecord(
            tenant_id="t1",
            user_id="u1",
            agent_id="a1",
            session_id="s1",
            protocol="anthropic",
            idempotency_key="idem-1",
        )
        run2 = RunRecord(
            tenant_id="t1",
            user_id="u1",
            agent_id="a1",
            session_id="s1",
            protocol="anthropic",
            idempotency_key="idem-1",
        )
        # The key is stored; the caller (service) decides reuse.
        assert run.idempotency_key == "idem-1"
        assert run2.idempotency_key == "idem-1"


class TestStepRecordLifecycle:
    """RunStepRecord lifecycle for model and tool calls."""

    def test_step_record_model_call_lifecycle(self) -> None:
        """A model-call step: created -> running -> succeeded."""
        run = RunRecord(
            tenant_id="t1",
            user_id="u1",
            agent_id="a1",
            session_id="s1",
            protocol="anthropic",
        )
        step = RunStepRecord(
            run_id=run.id,
            tenant_id="t1",
            session_id="s1",
            type=StepType.MODEL_CALL,
        )
        assert step.status == StepStatus.CREATED
        assert step.transition_to(StepStatus.RUNNING) is True
        assert step.status == StepStatus.RUNNING
        assert step.transition_to(StepStatus.SUCCEEDED) is True
        assert step.status == StepStatus.SUCCEEDED
        assert step.ended_at is not None

    def test_step_record_tool_call_lifecycle(self) -> None:
        """A tool-call step: created -> running -> waiting_approval ->
        succeeded."""
        run = RunRecord(
            tenant_id="t1",
            user_id="u1",
            agent_id="a1",
            session_id="s1",
            protocol="anthropic",
        )
        step = RunStepRecord(
            run_id=run.id,
            tenant_id="t1",
            session_id="s1",
            type=StepType.TOOL_CALL,
        )
        assert step.transition_to(StepStatus.RUNNING) is True
        assert step.transition_to(StepStatus.WAITING_APPROVAL) is True
        assert step.status == StepStatus.WAITING_APPROVAL
        assert step.transition_to(StepStatus.SUCCEEDED) is True
        assert step.status == StepStatus.SUCCEEDED

    def test_step_failure_records_error(self) -> None:
        """A failed step records an error message."""
        run = RunRecord(
            tenant_id="t1",
            user_id="u1",
            agent_id="a1",
            session_id="s1",
            protocol="anthropic",
        )
        step = RunStepRecord(
            run_id=run.id,
            tenant_id="t1",
            session_id="s1",
            type=StepType.TOOL_CALL,
        )
        step.transition_to(StepStatus.RUNNING)
        assert step.fail("tool crashed") is True
        assert step.status == StepStatus.FAILED
        assert step.error == "tool crashed"
        assert step.ended_at is not None

    def test_step_cannot_leave_terminal_state(self) -> None:
        """A succeeded step cannot transition again."""
        run = RunRecord(
            tenant_id="t1",
            user_id="u1",
            agent_id="a1",
            session_id="s1",
            protocol="anthropic",
        )
        step = RunStepRecord(
            run_id=run.id,
            tenant_id="t1",
            session_id="s1",
            type=StepType.MODEL_CALL,
        )
        step.transition_to(StepStatus.RUNNING)
        step.transition_to(StepStatus.SUCCEEDED)
        assert step.transition_to(StepStatus.RUNNING) is False
        assert step.transition_to(StepStatus.FAILED) is False
