# -*- coding: utf-8 -*-
"""Phase 6 TDD: Knowledge ACL and citation trace."""
import pytest

from xruntime._runtime._knowledge._governance import (
    ChunkACL,
    DocumentACL,
    filter_chunks_by_acl,
)
from xruntime._runtime._knowledge._retrieval import Citation, CitationTrace
from xruntime._runtime._iam import Principal


class _Chunk:
    """Test chunk."""

    def __init__(self, chunk_id: str, content: str = "") -> None:
        self.id = chunk_id
        self.content = content


class TestDocumentACL:
    """Document ACL enforcement."""

    def test_allows_same_tenant_wildcard_role(self) -> None:
        """A wildcard role allows any same-tenant principal."""
        acl = DocumentACL(
            tenant_id="t1",
            document_id="d1",
            allowed_roles=["*"],
        )
        principal = Principal(tenant_id="t1", user_id="u1", role="viewer")
        assert acl.allows(principal) is True

    def test_denies_cross_tenant(self) -> None:
        """Cross-tenant access is denied."""
        acl = DocumentACL(
            tenant_id="t1",
            document_id="d1",
            allowed_roles=["*"],
        )
        principal = Principal(tenant_id="t2", user_id="u1", role="owner")
        assert acl.allows(principal) is False

    def test_allows_specific_user(self) -> None:
        """A specific user in the allow list is permitted."""
        acl = DocumentACL(
            tenant_id="t1",
            document_id="d1",
            allowed_user_ids=["u1"],
            allowed_roles=[],
        )
        principal = Principal(tenant_id="t1", user_id="u1", role="viewer")
        assert acl.allows(principal) is True

    def test_denies_unlisted_user(self) -> None:
        """A user not in the allow list is denied."""
        acl = DocumentACL(
            tenant_id="t1",
            document_id="d1",
            allowed_user_ids=["u1"],
            allowed_roles=[],
        )
        principal = Principal(tenant_id="t1", user_id="u2", role="viewer")
        assert acl.allows(principal) is False


class TestChunkACLFiltering:
    """Chunk-level ACL filtering."""

    def test_filter_chunks_by_acl(self) -> None:
        """Only ACL-allowed chunks should be returned."""
        chunks = [
            _Chunk("c1", "public content"),
            _Chunk("c2", "private content"),
            _Chunk("c3", "secret content"),
        ]
        acls = {
            "c1": ChunkACL(
                tenant_id="t1",
                document_id="d1",
                chunk_id="c1",
                allowed_roles=["*"],
            ),
            "c2": ChunkACL(
                tenant_id="t1",
                document_id="d1",
                chunk_id="c2",
                allowed_user_ids=["u1"],
                allowed_roles=[],
            ),
            "c3": ChunkACL(
                tenant_id="t1",
                document_id="d1",
                chunk_id="c3",
                allowed_user_ids=["admin"],
                allowed_roles=[],
            ),
        }
        principal = Principal(tenant_id="t1", user_id="u1", role="viewer")
        allowed = filter_chunks_by_acl(chunks, acls, principal)
        # c1 (wildcard) + c2 (user u1) = 2 chunks; c3 denied.
        assert len(allowed) == 2
        assert {c.id for c in allowed} == {"c1", "c2"}

    def test_no_acl_means_deny(self) -> None:
        """A chunk without an ACL is denied (default deny)."""
        chunks = [_Chunk("c1", "content")]
        principal = Principal(tenant_id="t1", user_id="u1", role="owner")
        allowed = filter_chunks_by_acl(chunks, {}, principal)
        assert len(allowed) == 0


class TestCitationTrace:
    """Citation trace for provenance."""

    def test_citation_carries_source_ids(self) -> None:
        """A citation should carry kb/document/chunk ids."""
        cite = Citation(
            kb_id="kb1",
            document_id="d1",
            chunk_id="c1",
            version="2.0",
            content_snippet="hello world",
        )
        assert cite.kb_id == "kb1"
        assert cite.document_id == "d1"
        assert cite.chunk_id == "c1"
        assert cite.version == "2.0"

    def test_citation_trace_to_metadata(self) -> None:
        """CitationTrace should serialize to a metadata list."""
        trace = CitationTrace()
        trace.add(Citation(kb_id="kb1", document_id="d1", chunk_id="c1"))
        trace.add(Citation(kb_id="kb1", document_id="d2", chunk_id="c2"))
        meta = trace.to_metadata()
        assert len(meta) == 2
        assert meta[0]["chunk_id"] == "c1"
        assert meta[1]["chunk_id"] == "c2"
