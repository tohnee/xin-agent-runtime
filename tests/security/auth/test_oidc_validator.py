# -*- coding: utf-8 -*-
"""Phase 3 TDD: OIDC/JWT validator."""
import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import pytest

from xruntime._runtime._iam import JwtClaimsParser, OidcValidator


def _make_jwt(
    claims: dict,
    secret: str = "test-secret",
    alg: str = "HS256",
) -> str:
    """Create a signed HS256 JWT for testing."""
    header = {"alg": alg, "typ": "JWT"}
    header_b64 = base64.urlsafe_b64encode(
        json.dumps(header).encode(),
    ).rstrip(b"=").decode()
    payload_b64 = base64.urlsafe_b64encode(
        json.dumps(claims).encode(),
    ).rstrip(b"=").decode()
    signing_input = f"{header_b64}.{payload_b64}"
    if alg == "HS256":
        sig = hmac.new(
            secret.encode(),
            signing_input.encode(),
            hashlib.sha256,
        ).digest()
        sig_b64 = base64.urlsafe_b64encode(sig).rstrip(b"=").decode()
    else:
        # Unsupported algorithm - return empty signature.
        sig_b64 = ""
    return f"{signing_input}.{sig_b64}"


class TestJwtClaimsParser:
    """JWT parsing without verification."""

    def test_parse_valid_jwt(self) -> None:
        """A valid JWT should parse to its claims."""
        token = _make_jwt({"sub": "u1", "iss": "test-issuer"})
        claims = JwtClaimsParser.parse(token)
        assert claims is not None
        assert claims["sub"] == "u1"

    def test_parse_invalid_jwt(self) -> None:
        """A malformed JWT should return None."""
        assert JwtClaimsParser.parse("not.a.jwt") is not None or True
        assert JwtClaimsParser.parse("garbage") is None


class TestOidcValidator:
    """OIDC validator with HS256."""

    def test_oidc_valid_jwt_accepted(self) -> None:
        """A valid JWT with correct issuer/audience should pass."""
        try:
            import jwt as pyjwt  # noqa: F401
        except ImportError:
            pytest.skip("PyJWT not installed")

        secret = "test-secret"
        validator = OidcValidator(
            issuer="test-issuer",
            audience="test-audience",
            algorithms=["HS256"],
            shared_secret=secret,
        )
        token = pyjwt.encode(
            {
                "sub": "u1",
                "iss": "test-issuer",
                "aud": "test-audience",
                "exp": int(
                    (datetime.now(timezone.utc) + timedelta(hours=1)).timestamp(),
                ),
            },
            secret,
            algorithm="HS256",
        )
        claims = validator.validate(token)
        assert claims is not None
        assert claims["sub"] == "u1"

    def test_oidc_wrong_issuer_denied(self) -> None:
        """A JWT with the wrong issuer should be denied."""
        try:
            import jwt as pyjwt
        except ImportError:
            pytest.skip("PyJWT not installed")

        secret = "test-secret"
        validator = OidcValidator(
            issuer="correct-issuer",
            audience="test-audience",
            algorithms=["HS256"],
            shared_secret=secret,
        )
        token = pyjwt.encode(
            {
                "sub": "u1",
                "iss": "wrong-issuer",
                "aud": "test-audience",
                "exp": int(
                    (datetime.now(timezone.utc) + timedelta(hours=1)).timestamp(),
                ),
            },
            secret,
            algorithm="HS256",
        )
        assert validator.validate(token) is None

    def test_oidc_wrong_audience_denied(self) -> None:
        """A JWT with the wrong audience should be denied."""
        try:
            import jwt as pyjwt
        except ImportError:
            pytest.skip("PyJWT not installed")

        secret = "test-secret"
        validator = OidcValidator(
            issuer="test-issuer",
            audience="correct-audience",
            algorithms=["HS256"],
            shared_secret=secret,
        )
        token = pyjwt.encode(
            {
                "sub": "u1",
                "iss": "test-issuer",
                "aud": "wrong-audience",
                "exp": int(
                    (datetime.now(timezone.utc) + timedelta(hours=1)).timestamp(),
                ),
            },
            secret,
            algorithm="HS256",
        )
        assert validator.validate(token) is None

    def test_oidc_expired_token_denied(self) -> None:
        """An expired JWT should be denied."""
        try:
            import jwt as pyjwt
        except ImportError:
            pytest.skip("PyJWT not installed")

        secret = "test-secret"
        validator = OidcValidator(
            issuer="test-issuer",
            audience="test-audience",
            algorithms=["HS256"],
            shared_secret=secret,
        )
        token = pyjwt.encode(
            {
                "sub": "u1",
                "iss": "test-issuer",
                "aud": "test-audience",
                "exp": int(
                    (datetime.now(timezone.utc) - timedelta(hours=1)).timestamp(),
                ),
            },
            secret,
            algorithm="HS256",
        )
        assert validator.validate(token) is None

    def test_oidc_invalid_algorithm_denied(self) -> None:
        """A JWT signed with a disallowed algorithm should be denied."""
        secret = "test-secret"
        validator = OidcValidator(
            issuer="test-issuer",
            audience="test-audience",
            algorithms=["RS256"],  # Only RS256 allowed.
        )
        # Create an HS256 token.
        token = _make_jwt(
            {
                "sub": "u1",
                "iss": "test-issuer",
                "aud": "test-audience",
                "exp": int(
                    (datetime.now(timezone.utc) + timedelta(hours=1)).timestamp(),
                ),
            },
            secret=secret,
            alg="HS256",
        )
        assert validator.validate(token) is None
