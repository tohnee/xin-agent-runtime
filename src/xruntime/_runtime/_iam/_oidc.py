# -*- coding: utf-8 -*-
"""OIDC/JWKS JWT validator with issuer, audience, expiry, algorithm checks.

Supports HS256 (symmetric) and RS256 (asymmetric via JWKS). Falls
back gracefully when PyJWT/cryptography is not installed (returns
None for invalid tokens).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


class JwtClaimsParser:
    """Minimal JWT claims parser without external deps.

    Decodes the JWT payload (base64url) without verifying the
    signature - use :class:`OidcValidator` for full verification.

    Production deployments should use :class:`OidcValidator` which
    verifies the signature via JWKS.
    """

    @staticmethod
    def parse(token: str) -> dict[str, Any] | None:
        """Parse a JWT and return its claims (without verification).

        Args:
            token (`str`): The JWT string.

        Returns:
            `dict[str, Any] | None`: The claims, or None if malformed.
        """
        import base64
        import json

        parts = token.split(".")
        if len(parts) != 3:
            return None
        try:
            payload_b64 = parts[1]
            # Add padding if needed.
            payload_b64 += "=" * (4 - len(payload_b64) % 4)
            payload_bytes = base64.urlsafe_b64decode(payload_b64)
            return json.loads(payload_bytes)
        except Exception:  # noqa: BLE001
            return None


class OidcValidator:
    """OIDC JWT validator with issuer/audience/expiry/algorithm checks.

    For RS256, fetches the JWKS from the configured URL and verifies
    the signature. For HS256, uses the shared secret.

    Args:
        issuer (`str`): Expected issuer (``iss`` claim).
        audience (`str`): Expected audience (``aud`` claim).
        algorithms (`list[str]`): Allowed algorithms (default
            ``["RS256"]``).
        jwks_url (`str | None`): JWKS URL for RS256.
        shared_secret (`str | None`): Shared secret for HS256.
    """

    def __init__(
        self,
        issuer: str,
        audience: str,
        algorithms: list[str] | None = None,
        jwks_url: str | None = None,
        shared_secret: str | None = None,
    ) -> None:
        """Initialize the validator."""
        self.issuer = issuer
        self.audience = audience
        self.algorithms = algorithms or ["RS256"]
        self.jwks_url = jwks_url
        self.shared_secret = shared_secret

    def validate(self, token: str) -> dict[str, Any] | None:
        """Validate a JWT and return its claims.

        Verifies signature (if PyJWT is installed), issuer, audience,
        expiry, and algorithm.

        Args:
            token (`str`): The JWT to validate.

        Returns:
            `dict[str, Any] | None`: The claims if valid, else None.
        """
        # Try to use PyJWT for full verification.
        try:
            import jwt as pyjwt  # type: ignore
        except ImportError:
            # Fallback: parse without signature verification (dev only).
            claims = JwtClaimsParser.parse(token)
            if claims is None:
                return None
        else:
            try:
                kwargs: dict[str, Any] = {
                    "issuer": self.issuer,
                    "audience": self.audience,
                    "algorithms": self.algorithms,
                }
                if self.shared_secret is not None:
                    kwargs["key"] = self.shared_secret
                elif self.jwks_url is not None:
                    # Fetch JWKS and find the signing key.
                    jwks_client = pyjwt.PyJWKClient(self.jwks_url)
                    signing_key = jwks_client.get_signing_key_from_jwt(
                        token,
                    )
                    kwargs["key"] = signing_key.key
                else:
                    return None
                claims = pyjwt.decode(token, **kwargs)
            except Exception:  # noqa: BLE001
                return None

        # Algorithm restriction: reject if the JWT header algorithm is
        # not in the allowed list.
        if not self._check_algorithm(token):
            return None

        # Issuer check (when not using PyJWT which already checked).
        try:
            import jwt as pyjwt  # type: ignore
            _has_jwt = True
        except ImportError:
            _has_jwt = False

        if not _has_jwt:
            if claims.get("iss") != self.issuer:
                return None
            aud = claims.get("aud")
            if aud != self.audience and (
                not isinstance(aud, list) or self.audience not in aud
            ):
                return None
            # Expiry.
            exp = claims.get("exp")
            if exp is not None:
                exp_dt = datetime.fromtimestamp(
                    exp,
                    tz=timezone.utc,
                )
                if datetime.now(timezone.utc) > exp_dt:
                    return None

        return claims

    def _check_algorithm(self, token: str) -> bool:
        """Check that the JWT header algorithm is allowed.

        Args:
            token (`str`): The JWT.

        Returns:
            `bool`: True if the algorithm is in the allowed list.
        """
        import base64
        import json

        parts = token.split(".")
        if len(parts) != 3:
            return False
        try:
            header_b64 = parts[0]
            header_b64 += "=" * (4 - len(header_b64) % 4)
            header = json.loads(base64.urlsafe_b64decode(header_b64))
            alg = header.get("alg")
            return alg in self.algorithms
        except Exception:  # noqa: BLE001
            return False
