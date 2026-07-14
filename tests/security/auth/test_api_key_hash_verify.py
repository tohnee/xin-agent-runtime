# -*- coding: utf-8 -*-
"""Phase 3 TDD: API key store hashing, scopes, expiry, revocation."""
from datetime import datetime, timedelta

import pytest

from xruntime._runtime._iam import ApiKeyStore, generate_api_key


class TestApiKeyHash:
    """API key hashing and verification."""

    def test_api_key_hash_verify(self) -> None:
        """A created key should verify successfully."""
        store = ApiKeyStore()
        plaintext, record = store.create_key(
            tenant_id="t1",
            user_id="u1",
            scopes=["chat"],
        )
        verified = store.verify(plaintext)
        assert verified is not None
        assert verified.id == record.id
        assert verified.tenant_id == "t1"

    def test_api_key_plaintext_never_returned(self) -> None:
        """The plaintext key should not appear in the record."""
        store = ApiKeyStore()
        plaintext, record = store.create_key("t1", "u1")
        assert plaintext not in record.model_dump_json()
        assert record.key_hash != plaintext

    def test_api_key_revoked_denied(self) -> None:
        """A revoked key should fail verification."""
        store = ApiKeyStore()
        plaintext, record = store.create_key("t1", "u1")
        assert store.revoke(record.id) is True
        assert store.verify(plaintext) is None

    def test_api_key_expired_denied(self) -> None:
        """An expired key should fail verification."""
        store = ApiKeyStore()
        plaintext, record = store.create_key(
            "t1",
            "u1",
            expires_in_seconds=-1,  # Already expired.
        )
        assert store.verify(plaintext) is None

    def test_api_key_scope_required(self) -> None:
        """Keys carry scopes for authorization."""
        store = ApiKeyStore()
        _, record = store.create_key(
            "t1",
            "u1",
            scopes=["chat", "tool"],
        )
        assert "chat" in record.scopes
        assert "tool" in record.scopes

    def test_api_key_last_used_updated(self) -> None:
        """Verification should update last_used_at."""
        store = ApiKeyStore()
        plaintext, record = store.create_key("t1", "u1")
        assert record.last_used_at is None
        store.verify(plaintext)
        fetched = store.get(record.id)
        assert fetched is not None
        assert fetched.last_used_at is not None

    def test_invalid_key_returns_none(self) -> None:
        """An unknown key should return None."""
        store = ApiKeyStore()
        assert store.verify("xrk_invalid") is None

    def test_generate_api_key_format(self) -> None:
        """Generated keys should have the correct prefix."""
        plaintext, key_hash = generate_api_key()
        assert plaintext.startswith("xrk_")
        assert len(key_hash) == 64  # SHA-256 hex.
