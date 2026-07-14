# -*- coding: utf-8 -*-
"""Network egress policy - default deny with domain allowlist.

Enforces a default-deny stance on outbound network traffic: only hosts
listed in the allowlist are reachable. The cloud metadata IP
``169.254.169.254`` is always blocked to prevent SSRF-driven
credential theft, even when it appears in the allowlist or the
allowlist contains a broad ``"*"`` wildcard.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass
class NetworkCheck:
    """Result of a network egress check.

    Attributes:
        allowed (`bool`): Whether the egress is allowed.
        reason (`str | None`): Human-readable reason when denied.
    """

    allowed: bool
    reason: str | None = None


# Cloud metadata endpoints - always blocked to prevent SSRF.
_METADATA_HOSTS: frozenset[str] = frozenset(
    {
        "169.254.169.254",
        "fd00:ec2::254",
        "metadata.google.internal",
        "metadata.azure.com",
    }
)

# Link-local prefix (169.254.0.0/16) - always blocked.
_LINK_LOCAL_PREFIX = "169.254."


class NetworkPolicy:
    """Default-deny network egress policy with an optional allowlist.

    Args:
        allowlist (`Iterable[str] | None`): Allowed host patterns. Each
            entry is either an exact hostname (``"pypi.org"``), a
            wildcard (``"*.pypi.org"``) matching subdomains, or ``"*"``
            to allow any host (metadata IPs remain blocked). ``None``
            or empty means deny all.
    """

    def __init__(self, allowlist: Iterable[str] | None) -> None:
        """Initialize the policy."""
        if allowlist is None:
            self._allow: frozenset[str] = frozenset()
        else:
            self._allow = frozenset(
                h.lower().strip() for h in allowlist if h and h.strip()
            )

    def check_egress(self, host: str) -> NetworkCheck:
        """Check whether egress to ``host`` is allowed.

        Args:
            host (`str`): The target hostname or IP address.

        Returns:
            `NetworkCheck`: The validation result.
        """
        target = host.lower().strip()

        # 1. Always block cloud metadata endpoints (SSRF protection).
        if target in _METADATA_HOSTS or target.startswith(_LINK_LOCAL_PREFIX):
            return NetworkCheck(
                allowed=False,
                reason="blocked cloud metadata address (SSRF protection)",
            )

        # 2. Default deny: empty allowlist rejects everything else.
        if not self._allow:
            return NetworkCheck(
                allowed=False,
                reason="network default-deny: no allowlist configured",
            )

        # 3. Allowlist match.
        for pattern in self._allow:
            if self._match(pattern, target):
                return NetworkCheck(allowed=True)

        return NetworkCheck(
            allowed=False,
            reason=f"host not in egress allowlist: {target}",
        )

    @staticmethod
    def _match(pattern: str, host: str) -> bool:
        """Match a host against an allowlist pattern.

        Args:
            pattern (`str`): The allowlist pattern.
            host (`str`): The target host.

        Returns:
            `bool`: Whether the pattern matches.
        """
        if pattern == "*":
            return True
        if pattern.startswith("*."):
            suffix = pattern[1:]  # ".pypi.org"
            return host.endswith(suffix) and len(host) > len(suffix)
        return pattern == host
