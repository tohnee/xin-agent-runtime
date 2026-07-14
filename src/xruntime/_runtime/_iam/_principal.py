# -*- coding: utf-8 -*-
"""Principal model - the authenticated identity.

A Principal carries tenant_id, user_id, role, scopes, and authorized
kb_ids. It is produced by the auth middleware from an API key or JWT.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class Principal(BaseModel):
    """An authenticated principal.

    Args:
        tenant_id (`str`): Tenant scope.
        user_id (`str`): User id.
        role (`str`): Role name (e.g. ``"owner"``, ``"admin"``,
            ``"viewer"``).
        scopes (`list[str]`): Authorized scopes.
        kb_ids (`list[str]`): Authorized knowledge-base ids.
        auth_method (`str`): How the principal authenticated
            (``"api_key"``, ``"oidc"``, ``"service_account"``).
        is_service_account (`bool`): True if a service account.
    """

    tenant_id: str
    user_id: str
    role: str = "viewer"
    scopes: list[str] = Field(default_factory=list)
    kb_ids: list[str] = Field(default_factory=list)
    auth_method: str = "api_key"
    is_service_account: bool = False
