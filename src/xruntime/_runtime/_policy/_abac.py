# -*- coding: utf-8 -*-
"""ABAC resource matching.

Provides attribute-based access control: matches a principal's
attributes against a resource's attributes (tenant, owner, ACL).
"""
from __future__ import annotations

from typing import Any


def resource_tenant_matches(
    principal_tenant_id: str,
    resource_tenant_id: str,
) -> bool:
    """Check if a principal's tenant matches a resource's tenant.

    Args:
        principal_tenant_id (`str`): The principal's tenant.
        resource_tenant_id (`str`): The resource's tenant.

    Returns:
        `bool`: True if they match.
    """
    return principal_tenant_id == resource_tenant_id


def evaluate_condition(
    condition: dict[str, Any] | None,
    context: dict[str, Any],
) -> bool:
    """Evaluate an ABAC condition against a context.

    Supported conditions:
    - ``{"resource_tenant_matches": true}`` - principal tenant must
      match resource tenant (context must include both).
    - ``{"role_in": ["owner", "admin"]}`` - principal role in list.
    - ``{"attribute_equals": {"key": "value"}}`` - context attribute
      equals value.

    Args:
        condition (`dict[str, Any] | None`): The condition.
        context (`dict[str, Any]`): The evaluation context.

    Returns:
        `bool`: True if the condition passes (or is None).
    """
    if condition is None:
        return True
    for key, expected in condition.items():
        if key == "resource_tenant_matches":
            if expected:
                pt = context.get("principal_tenant_id")
                rt = context.get("resource_tenant_id")
                if pt is None or rt is None or pt != rt:
                    return False
        elif key == "role_in":
            role = context.get("principal_role")
            if role not in expected:
                return False
        elif key == "attribute_equals":
            for attr, val in expected.items():
                if context.get(attr) != val:
                    return False
        elif key == "has_scope":
            scopes = context.get("principal_scopes", [])
            if expected not in scopes:
                return False
    return True
