# -*- coding: utf-8 -*-
"""Policy models for ABAC engine.

Defines the core data structures for policy evaluation:
PolicyDefinition, PolicyDecision, PolicyEffect, and Action.
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class PolicyEffect(str, Enum):
    """The effect of a policy rule.

    Values:
        ALLOW: The action is allowed.
        DENY: The action is denied.
    """

    ALLOW = "allow"
    DENY = "deny"


class Action(str, Enum):
    """Governed actions.

    Values:
        RUN_CHAT: Execute a chat run.
        EXECUTE_TOOL: Execute a tool.
        MANAGE_TENANT: Manage tenant settings.
        DELETE_TENANT: Delete the tenant.
        READ_RUN: Read a run record.
        QUERY_KB: Query a knowledge base.
        INGEST_DOCUMENT: Ingest a document.
        APPROVE_TOOL: Approve a tool call.
    """

    RUN_CHAT = "run_chat"
    EXECUTE_TOOL = "execute_tool"
    MANAGE_TENANT = "manage_tenant"
    DELETE_TENANT = "delete_tenant"
    READ_RUN = "read_run"
    QUERY_KB = "query_kb"
    INGEST_DOCUMENT = "ingest_document"
    APPROVE_TOOL = "approve_tool"


class PolicyDecision(BaseModel):
    """The result of evaluating a policy.

    Args:
        effect (`PolicyEffect`): Allow or deny.
        action (`str`): The action evaluated.
        reason (`str`): Human-readable reason.
        policy_id (`str | None`): The policy id that decided.
        policy_version (`str | None`): The policy version.
        obligations (`list[str]`): Required obligations (e.g.
            ``"require_approval"``).
        resource_tenant_id (`str | None`): The resource's tenant.
    """

    effect: PolicyEffect
    action: str
    reason: str = ""
    policy_id: str | None = None
    policy_version: str | None = None
    obligations: list[str] = Field(default_factory=list)
    resource_tenant_id: str | None = None
    decision_id: str = Field(default_factory=lambda: f"pd-{datetime.now().timestamp():.0f}")

    @property
    def allowed(self) -> bool:
        """`bool`: True if the decision is allow."""
        return self.effect == PolicyEffect.ALLOW

    @property
    def requires_approval(self) -> bool:
        """`bool`: True if the decision requires approval."""
        return "require_approval" in self.obligations


class PolicyDefinition(BaseModel):
    """A single policy rule.

    Args:
        id (`str`): Policy identifier.
        effect (`PolicyEffect`): Allow or deny.
        actions (`list[str]`): Actions this policy applies to.
        roles (`list[str]`): Roles this policy applies to.
        resource_types (`list[str]`): Resource types this policy
            applies to.
        condition (`dict[str, Any] | None`): Additional ABAC
            conditions (e.g. ``{"resource_tenant_matches": true}``).
        obligations (`list[str]`): Obligations on allow.
        version (`str`): Policy version.
        priority (`int`): Higher priority wins on conflict.
    """

    id: str
    effect: PolicyEffect
    actions: list[str] = Field(default_factory=lambda: ["*"])
    roles: list[str] = Field(default_factory=lambda: ["*"])
    resource_types: list[str] = Field(default_factory=lambda: ["*"])
    condition: dict[str, Any] | None = None
    obligations: list[str] = Field(default_factory=list)
    version: str = "1.0"
    priority: int = 0
