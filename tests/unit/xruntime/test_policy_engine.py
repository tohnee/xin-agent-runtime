# -*- coding: utf-8 -*-
"""Phase 3 TDD: Policy engine ABAC evaluation."""
from typing import Any

import pytest

from xruntime._runtime._policy import (
    Action,
    PolicyDecision,
    PolicyDefinition,
    PolicyEffect,
    PolicyEngine,
)
from xruntime._runtime._iam import Principal


class _Resource:
    """Test resource with tenant_id."""

    def __init__(self, tenant_id: str, resource_id: str = "r1") -> None:
        self.tenant_id = tenant_id
        self.resource_id = resource_id


class TestPolicyEngineDeny:
    """Default deny behavior."""

    def test_unknown_action_default_deny(self) -> None:
        """Unknown actions should be denied."""
        engine = PolicyEngine()
        principal = Principal(tenant_id="t1", user_id="u1", role="owner")
        decision = engine.evaluate(principal, "unknown_action")
        assert decision.effect == PolicyEffect.DENY
        assert "no matching policy" in decision.reason

    def test_no_policy_default_deny(self) -> None:
        """No matching policy should deny."""
        engine = PolicyEngine()
        principal = Principal(tenant_id="t1", user_id="u1", role="viewer")
        decision = engine.evaluate(principal, Action.EXECUTE_TOOL)
        assert decision.effect == PolicyEffect.DENY

    def test_resource_tenant_mismatch_denied(self) -> None:
        """Resource tenant mismatch should deny."""
        engine = PolicyEngine()
        engine.register(
            PolicyDefinition(
                id="allow_all",
                effect=PolicyEffect.ALLOW,
                actions=["*"],
                roles=["*"],
            ),
        )
        principal = Principal(tenant_id="t1", user_id="u1", role="owner")
        resource = _Resource(tenant_id="t2")
        decision = engine.evaluate(
            principal,
            Action.READ_RUN,
            resource=resource,
        )
        assert decision.effect == PolicyEffect.DENY
        assert "tenant" in decision.reason


class TestPolicyEngineAllow:
    """Allow policies."""

    def test_owner_can_manage_tenant(self) -> None:
        """Owner role should be able to manage tenant."""
        engine = PolicyEngine()
        engine.register(
            PolicyDefinition(
                id="owner_manage",
                effect=PolicyEffect.ALLOW,
                actions=[Action.MANAGE_TENANT],
                roles=["owner"],
            ),
        )
        principal = Principal(tenant_id="t1", user_id="u1", role="owner")
        decision = engine.evaluate(principal, Action.MANAGE_TENANT)
        assert decision.effect == PolicyEffect.ALLOW

    def test_admin_cannot_delete_tenant(self) -> None:
        """Admin role should NOT be able to delete tenant."""
        engine = PolicyEngine()
        engine.register(
            PolicyDefinition(
                id="owner_delete",
                effect=PolicyEffect.ALLOW,
                actions=[Action.DELETE_TENANT],
                roles=["owner"],
            ),
        )
        admin = Principal(tenant_id="t1", user_id="u2", role="admin")
        decision = engine.evaluate(admin, Action.DELETE_TENANT)
        assert decision.effect == PolicyEffect.DENY

    def test_viewer_cannot_execute_tool(self) -> None:
        """Viewer role should not execute tools."""
        engine = PolicyEngine()
        engine.register(
            PolicyDefinition(
                id="tool_exec",
                effect=PolicyEffect.ALLOW,
                actions=[Action.EXECUTE_TOOL],
                roles=["owner", "admin"],
            ),
        )
        viewer = Principal(tenant_id="t1", user_id="u3", role="viewer")
        decision = engine.evaluate(viewer, Action.EXECUTE_TOOL)
        assert decision.effect == PolicyEffect.DENY


class TestPolicyDecision:
    """Policy decision metadata."""

    def test_policy_decision_has_reason(self) -> None:
        """Every decision should carry a reason."""
        engine = PolicyEngine()
        principal = Principal(tenant_id="t1", user_id="u1", role="owner")
        decision = engine.evaluate(principal, "anything")
        assert decision.reason != ""

    def test_policy_version_recorded_in_decision(self) -> None:
        """The matched policy version should be in the decision."""
        engine = PolicyEngine()
        engine.register(
            PolicyDefinition(
                id="v2_policy",
                effect=PolicyEffect.ALLOW,
                actions=[Action.RUN_CHAT],
                roles=["*"],
                version="2.1",
            ),
        )
        principal = Principal(tenant_id="t1", user_id="u1", role="owner")
        decision = engine.evaluate(principal, Action.RUN_CHAT)
        assert decision.policy_version == "2.1"
        assert decision.policy_id == "v2_policy"

    def test_policy_obligation_requires_approval(self) -> None:
        """Policies with obligations should flag approval requirement."""
        engine = PolicyEngine()
        engine.register(
            PolicyDefinition(
                id="approval_required",
                effect=PolicyEffect.ALLOW,
                actions=[Action.EXECUTE_TOOL],
                roles=["*"],
                obligations=["require_approval"],
            ),
        )
        principal = Principal(tenant_id="t1", user_id="u1", role="owner")
        decision = engine.evaluate(principal, Action.EXECUTE_TOOL)
        assert decision.effect == PolicyEffect.ALLOW
        assert decision.requires_approval is True


class TestPolicyABAC:
    """ABAC resource matching."""

    def test_same_tenant_allowed(self) -> None:
        """Same tenant principal+resource should allow."""
        engine = PolicyEngine()
        engine.register(
            PolicyDefinition(
                id="tenant_scoped",
                effect=PolicyEffect.ALLOW,
                actions=[Action.READ_RUN],
                roles=["*"],
                condition={"resource_tenant_matches": True},
            ),
        )
        principal = Principal(tenant_id="t1", user_id="u1", role="owner")
        resource = _Resource(tenant_id="t1")
        decision = engine.evaluate(principal, Action.READ_RUN, resource)
        assert decision.effect == PolicyEffect.ALLOW

    def test_cross_tenant_denied_by_condition(self) -> None:
        """Cross-tenant should deny even with matching policy."""
        engine = PolicyEngine()
        engine.register(
            PolicyDefinition(
                id="tenant_scoped",
                effect=PolicyEffect.ALLOW,
                actions=[Action.READ_RUN],
                roles=["*"],
                condition={"resource_tenant_matches": True},
            ),
        )
        principal = Principal(tenant_id="t1", user_id="u1", role="owner")
        resource = _Resource(tenant_id="t2")
        decision = engine.evaluate(principal, Action.READ_RUN, resource)
        assert decision.effect == PolicyEffect.DENY
