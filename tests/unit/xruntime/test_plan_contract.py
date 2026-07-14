# -*- coding: utf-8 -*-
"""Phase 0 baseline: RuntimeExecutionPlan contract freeze.

Verifies the plan serializes the expected fields and that client
``allowed_tools`` can only tighten (intersect), never widen, relative
to the tenant allowlist.
"""
import pytest

from xruntime._gateway._plan import (
    RuntimeExecutionPlan,
    WorkspacePolicy,
    KnowledgeScope,
    build_plan_from_request,
)
from xruntime._gateway._request import (
    ProtocolType,
    XRuntimeRequest,
)


class TestPlanSerialization:
    """RuntimeExecutionPlan serializes expected fields."""

    def test_runtime_execution_plan_serializes_expected_fields(
        self,
    ) -> None:
        """All governance fields should be present on the plan."""
        plan = RuntimeExecutionPlan(
            protocol=ProtocolType.ANTHROPIC,
            tenant_id="t1",
            user_id="u1",
            prompt="hello",
        )
        dump = plan.model_dump()
        expected = {
            "protocol",
            "tenant_id",
            "user_id",
            "session_id",
            "agent_name",
            "prompt",
            "system_prompt",
            "model_config_name",
            "fallback_model_config_name",
            "max_turns",
            "max_budget_usd",
            "permission_mode",
            "allowed_tools",
            "disallowed_tools",
            "workspace_policy",
            "knowledge_scope",
            "metadata",
        }
        assert expected.issubset(dump.keys()), (
            f"plan missing fields: {expected - set(dump.keys())}"
        )
        # Nested models present.
        assert isinstance(plan.workspace_policy, WorkspacePolicy)
        assert isinstance(plan.knowledge_scope, KnowledgeScope)

    def test_plan_defaults_are_safe(self) -> None:
        """Defaults must be safe (empty tools, local workspace, no budget)."""
        plan = RuntimeExecutionPlan(
            protocol=ProtocolType.ANTHROPIC,
            tenant_id="t1",
            user_id="u1",
            prompt="hi",
        )
        assert plan.allowed_tools == []
        assert plan.disallowed_tools == []
        assert plan.workspace_policy.backend == "local"
        assert plan.max_budget_usd is None
        assert plan.permission_mode == "default"


class TestPlanToolTightening:
    """Tenant allowlist can only tighten client-supplied tools."""

    def test_allowed_tools_can_only_tighten_with_tenant_allowlist(
        self,
    ) -> None:
        """Client tools outside the tenant allowlist must be dropped."""
        request = XRuntimeRequest(
            protocol=ProtocolType.ANTHROPIC,
            prompt="hi",
            allowed_tools=["Read", "Write", "Bash"],
        )
        plan = build_plan_from_request(
            request,
            tenant_tool_allowlist={"Read", "Write"},
        )
        # Bash is dropped (not in tenant allowlist); Read/Write kept.
        assert "Bash" not in plan.allowed_tools
        assert "Read" in plan.allowed_tools
        assert "Write" in plan.allowed_tools

    def test_allowed_tools_preserve_no_tenant_allowlist(self) -> None:
        """Without a tenant allowlist, client tools pass through."""
        request = XRuntimeRequest(
            protocol=ProtocolType.ANTHROPIC,
            prompt="hi",
            allowed_tools=["Read", "Write", "Bash"],
        )
        plan = build_plan_from_request(request)
        assert set(plan.allowed_tools) == {"Read", "Write", "Bash"}

    def test_disallowed_tools_always_applied(self) -> None:
        """Disallowed tools survive regardless of allowlist."""
        request = XRuntimeRequest(
            protocol=ProtocolType.ANTHROPIC,
            prompt="hi",
            disallowed_tools=["Bash"],
        )
        plan = build_plan_from_request(request)
        assert "Bash" in plan.disallowed_tools
