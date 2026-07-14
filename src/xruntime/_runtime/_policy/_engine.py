# -*- coding: utf-8 -*-
"""ABAC policy engine.

Evaluates (principal, action, resource, context) against registered
policies and returns a PolicyDecision. Default deny: unknown actions
or no matching policy results in deny.
"""
from __future__ import annotations

from typing import Any

from ._abac import evaluate_condition
from ._models import (
    Action,
    PolicyDecision,
    PolicyDefinition,
    PolicyEffect,
)


class PolicyEngine:
    """Evaluate policies for (principal, action, resource, context).

    Args:
        policies (`list[PolicyDefinition]`): Registered policies.
    """

    def __init__(
        self,
        policies: list[PolicyDefinition] | None = None,
    ) -> None:
        """Initialize the engine.

        Args:
            policies (`list[PolicyDefinition] | None`): Initial
                policies.
        """
        self._policies: list[PolicyDefinition] = list(policies or [])

    def register(self, policy: PolicyDefinition) -> None:
        """Register a policy.

        Args:
            policy (`PolicyDefinition`): The policy to register.
        """
        self._policies.append(policy)

    def evaluate(
        self,
        principal: Any,
        action: str,
        resource: Any = None,
        context: dict[str, Any] | None = None,
    ) -> PolicyDecision:
        """Evaluate a policy decision.

        Default deny: if no matching allow policy is found, deny.

        Args:
            principal (`Any`): The authenticated principal (must have
                ``tenant_id``, ``role``, ``user_id`` attributes).
            action (`str`): The action to evaluate.
            resource (`Any`): The target resource (must have
                ``tenant_id`` attribute if tenant-scoped).
            context (`dict[str, Any] | None`): Additional context.

        Returns:
            `PolicyDecision`: The decision.
        """
        ctx = self._build_context(principal, resource, context)

        # Resource tenant mismatch: always deny.
        if resource is not None:
            rt = self._resource_tenant(resource)
            pt = self._principal_tenant(principal)
            if rt is not None and pt is not None and rt != pt:
                return PolicyDecision(
                    effect=PolicyEffect.DENY,
                    action=action,
                    reason=(
                        f"resource tenant {rt!r} does not match "
                        f"principal tenant {pt!r}"
                    ),
                    resource_tenant_id=rt,
                )

        # Find matching policies, sorted by priority (desc).
        matching = sorted(
            [p for p in self._policies if self._matches(p, principal, action, ctx)],
            key=lambda p: p.priority,
            reverse=True,
        )

        if not matching:
            return PolicyDecision(
                effect=PolicyEffect.DENY,
                action=action,
                reason=f"no matching policy for action {action!r}",
            )

        # First match wins (highest priority). Deny always wins on
        # equal priority.
        top = matching[0]
        return PolicyDecision(
            effect=top.effect,
            action=action,
            reason=f"policy {top.id!r} {top.effect.value}",
            policy_id=top.id,
            policy_version=top.version,
            obligations=top.obligations if top.effect == PolicyEffect.ALLOW else [],
            resource_tenant_id=ctx.get("resource_tenant_id"),
        )

    def _matches(
        self,
        policy: PolicyDefinition,
        principal: Any,
        action: str,
        context: dict[str, Any],
    ) -> bool:
        """Check if a policy matches."""
        if "*" not in policy.actions and action not in policy.actions:
            return False
        role = self._principal_role(principal)
        if "*" not in policy.roles and role not in policy.roles:
            return False
        if not evaluate_condition(policy.condition, context):
            return False
        return True

    def _build_context(
        self,
        principal: Any,
        resource: Any,
        extra: dict[str, Any] | None,
    ) -> dict[str, Any]:
        """Build the evaluation context."""
        ctx: dict[str, Any] = {
            "principal_tenant_id": self._principal_tenant(principal),
            "principal_role": self._principal_role(principal),
            "principal_user_id": self._principal_user(principal),
            "principal_scopes": self._principal_scopes(principal),
            "resource_tenant_id": self._resource_tenant(resource),
        }
        if extra:
            ctx.update(extra)
        return ctx

    def _principal_tenant(self, principal: Any) -> str | None:
        return getattr(principal, "tenant_id", None)

    def _principal_role(self, principal: Any) -> str | None:
        return getattr(principal, "role", None)

    def _principal_user(self, principal: Any) -> str | None:
        return getattr(principal, "user_id", None)

    def _principal_scopes(self, principal: Any) -> list[str]:
        return getattr(principal, "scopes", []) or []

    def _resource_tenant(self, resource: Any) -> str | None:
        if resource is None:
            return None
        return getattr(resource, "tenant_id", None)
