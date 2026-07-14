# -*- coding: utf-8 -*-
"""Knowledge ACL - access control for documents and chunks.

Every document and chunk carries an ACL (list of allowed user ids /
roles). Retrieval filters chunks by the principal's ACL before
returning context. This prevents unauthorized data leaks in RAG.
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class DocumentACL(BaseModel):
    """Access control list for a document.

    Args:
        tenant_id (`str`): Owning tenant.
        document_id (`str`): Document id.
        allowed_user_ids (`list[str]`): Users allowed to read.
        allowed_roles (`list[str]`): Roles allowed to read.
            ``["*"]`` means everyone in the tenant.
        classification (`str`): Data classification
            (``"public"``, ``"internal"``, ``"confidential"``).
    """

    tenant_id: str
    document_id: str
    allowed_user_ids: list[str] = Field(default_factory=list)
    allowed_roles: list[str] = Field(default_factory=lambda: ["*"])
    classification: str = "internal"

    def allows(
        self,
        principal: Any,
    ) -> bool:
        """Check if a principal can access this document.

        Args:
            principal (`Any`): The principal (must have ``tenant_id``,
                ``user_id``, ``role``).

        Returns:
            `bool`: True if access is allowed.
        """
        if getattr(principal, "tenant_id", None) != self.tenant_id:
            return False
        if "*" in self.allowed_roles:
            return True
        if getattr(principal, "role", None) in self.allowed_roles:
            return True
        if getattr(principal, "user_id", None) in self.allowed_user_ids:
            return True
        return False


class ChunkACL(BaseModel):
    """Access control list for a single chunk.

    Inherits from its parent document's ACL but can be tightened.

    Args:
        tenant_id (`str`): Owning tenant.
        document_id (`str`): Parent document id.
        chunk_id (`str`): Chunk id.
        allowed_user_ids (`list[str]`): Users allowed to read.
        allowed_roles (`list[str]`): Roles allowed.
    """

    tenant_id: str
    document_id: str
    chunk_id: str
    allowed_user_ids: list[str] = Field(default_factory=list)
    allowed_roles: list[str] = Field(default_factory=lambda: ["*"])

    def allows(self, principal: Any) -> bool:
        """Check if a principal can access this chunk.

        Args:
            principal (`Any`): The principal.

        Returns:
            `bool`: True if access is allowed.
        """
        if getattr(principal, "tenant_id", None) != self.tenant_id:
            return False
        if "*" in self.allowed_roles:
            return True
        if getattr(principal, "role", None) in self.allowed_roles:
            return True
        if getattr(principal, "user_id", None) in self.allowed_user_ids:
            return True
        return False


def filter_chunks_by_acl(
    chunks: list[Any],
    acls: dict[str, ChunkACL],
    principal: Any,
) -> list[Any]:
    """Filter chunks by the principal's ACL.

    Args:
        chunks (`list[Any]`): Candidate chunks (each must have ``id``).
        acls (`dict[str, ChunkACL]`): Chunk id -> ACL.
        principal (`Any`): The requesting principal.

    Returns:
        `list[Any]`: Only chunks the principal is allowed to see.
    """
    allowed: list[Any] = []
    for chunk in chunks:
        chunk_id = getattr(chunk, "id", None) or getattr(chunk, "chunk_id", None)
        acl = acls.get(chunk_id)
        if acl is None:
            continue  # No ACL = default deny.
        if acl.allows(principal):
            allowed.append(chunk)
    return allowed
