# -*- coding: utf-8 -*-
"""Production API key store with hashing, scopes, expiry, and revocation.

API keys are stored as SHA-256 hashes - the plaintext key is only
available at creation time. Supports scopes, expiry, revocation, and
last-used tracking.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from pydantic import BaseModel, Field


def _hash_key(plaintext: str) -> str:
    """Hash an API key with SHA-256.

    Args:
        plaintext (`str`): The plaintext API key.

    Returns:
        `str`: The hex digest.
    """
    return hashlib.sha256(plaintext.encode()).hexdigest()


def generate_api_key() -> tuple[str, str]:
    """Generate a new plaintext key and its hash.

    Returns:
        `tuple[str, str]`: (plaintext_key, key_hash).
    """
    plaintext = "xrk_" + secrets.token_urlsafe(32)
    return plaintext, _hash_key(plaintext)


class ApiKeyRecord(BaseModel):
    """A stored API key record.

    Args:
        id (`str`): Key id.
        tenant_id (`str`): Owning tenant.
        user_id (`str`): Owning user.
        key_hash (`str`): SHA-256 hash of the key.
        scopes (`list[str]`): Authorized scopes.
        expires_at (`datetime | None`): Expiry timestamp.
        revoked (`bool`): Revocation flag.
        last_used_at (`datetime | None`): Last-used timestamp.
        created_at (`datetime`): Creation timestamp.
    """

    id: str
    tenant_id: str
    user_id: str
    key_hash: str
    scopes: list[str] = Field(default_factory=list)
    expires_at: datetime | None = None
    revoked: bool = False
    last_used_at: datetime | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now())


class ApiKeyStore:
    """In-memory API key store with hashing and revocation.

    Production deployments should back this with PostgreSQL; the
    interface is the same.

    Args:
        keys (`list[ApiKeyRecord]`): Pre-loaded keys.
    """

    def __init__(self, keys: list[ApiKeyRecord] | None = None) -> None:
        """Initialize the store."""
        self._keys: dict[str, ApiKeyRecord] = {
            k.id: k for k in (keys or [])
        }
        self._by_hash: dict[str, str] = {
            k.key_hash: k.id for k in (keys or [])
        }

    def create_key(
        self,
        tenant_id: str,
        user_id: str,
        scopes: list[str] | None = None,
        expires_in_seconds: int | None = None,
    ) -> tuple[str, ApiKeyRecord]:
        """Create a new API key.

        Args:
            tenant_id (`str`): Owning tenant.
            user_id (`str`): Owning user.
            scopes (`list[str] | None`): Authorized scopes.
            expires_in_seconds (`int | None`): TTL in seconds.

        Returns:
            `tuple[str, ApiKeyRecord]`: (plaintext_key, record).
        """
        plaintext, key_hash = generate_api_key()
        record = ApiKeyRecord(
            id="key_" + secrets.token_urlsafe(8),
            tenant_id=tenant_id,
            user_id=user_id,
            key_hash=key_hash,
            scopes=scopes or [],
            expires_at=(
                datetime.now() + timedelta(seconds=expires_in_seconds)
                if expires_in_seconds
                else None
            ),
        )
        self._keys[record.id] = record
        self._by_hash[key_hash] = record.id
        return plaintext, record

    def verify(self, plaintext: str) -> ApiKeyRecord | None:
        """Verify a plaintext API key.

        Args:
            plaintext (`str`): The key to verify.

        Returns:
            `ApiKeyRecord | None`: The record if valid, ``None`` if
                not found, revoked, or expired.
        """
        key_hash = _hash_key(plaintext)
        key_id = self._by_hash.get(key_hash)
        if key_id is None:
            return None
        record = self._keys[key_id]
        if record.revoked:
            return None
        if record.expires_at is not None:
            if datetime.now() > record.expires_at:
                return None
        record.last_used_at = datetime.now()
        return record

    def revoke(self, key_id: str) -> bool:
        """Revoke an API key.

        Args:
            key_id (`str`): The key id.

        Returns:
            `bool`: True if revoked.
        """
        record = self._keys.get(key_id)
        if record is None:
            return False
        record.revoked = True
        return True

    def get(self, key_id: str) -> ApiKeyRecord | None:
        """Fetch a key record by id (without the plaintext).

        Args:
            key_id (`str`): The key id.

        Returns:
            `ApiKeyRecord | None`: The record or None.
        """
        return self._keys.get(key_id)
