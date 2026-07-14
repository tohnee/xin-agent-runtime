# -*- coding: utf-8 -*-
"""Phase 3 acceptance: API key lifecycle."""
import pytest

from xruntime._runtime._iam import ApiKeyStore


pytestmark = [pytest.mark.acceptance, pytest.mark.asyncio]


class TestApiKeyLifecycleAcceptance:
    """API key create -> auth -> revoke -> deny lifecycle."""

    async def test_api_key_lifecycle(self) -> None:
        """Create, verify, revoke, verify-fails."""
        store = ApiKeyStore()
        plaintext, record = store.create_key(
            tenant_id="t1",
            user_id="u1",
            scopes=["chat"],
        )
        # Auth succeeds.
        verified = store.verify(plaintext)
        assert verified is not None
        assert verified.id == record.id
        # Revoke.
        assert store.revoke(record.id) is True
        # Subsequent auth fails.
        assert store.verify(plaintext) is None

    async def test_api_key_never_stored_plaintext(self) -> None:
        """The plaintext key must not appear in storage."""
        store = ApiKeyStore()
        plaintext, record = store.create_key("t1", "u1")
        # The record's JSON should not contain the plaintext.
        assert plaintext not in record.model_dump_json()
        # Only the hash is stored.
        assert record.key_hash != plaintext
        assert len(record.key_hash) == 64  # SHA-256 hex
