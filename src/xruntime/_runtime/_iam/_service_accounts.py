# -*- coding: utf-8 -*-
"""Service account principal."""
from __future__ import annotations

from ._principal import Principal


class ServiceAccountPrincipal(Principal):
    """A service account principal.

    Service accounts authenticate via API keys (not OIDC) and carry
    a fixed set of scopes. They are used for machine-to-machine access.

    Args:
        tenant_id (`str`): Tenant scope.
        service_account_id (`str`): Service account id.
        scopes (`list[str]`): Authorized scopes.
    """

    def __init__(
        self,
        tenant_id: str,
        service_account_id: str,
        scopes: list[str] | None = None,
    ) -> None:
        """Initialize the service account principal.

        Args:
            tenant_id (`str`): Tenant scope.
            service_account_id (`str`): Service account id.
            scopes (`list[str] | None`): Authorized scopes.
        """
        super().__init__(
            tenant_id=tenant_id,
            user_id=service_account_id,
            role="service_account",
            scopes=scopes or [],
            auth_method="service_account",
            is_service_account=True,
        )
