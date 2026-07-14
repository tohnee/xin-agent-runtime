# -*- coding: utf-8 -*-
"""Citation trace - links retrieved chunks to their source document.

Every retrieved chunk carries a Citation with KB id, document id, chunk
id, and version. The agent's response metadata includes these citations
so the provenance of every claim is traceable.
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class Citation(BaseModel):
    """A citation linking a response to its source chunk.

    Args:
        kb_id (`str`): Knowledge base id.
        document_id (`str`): Document id.
        chunk_id (`str`): Chunk id.
        version (`str`): Document version.
        content_snippet (`str`): The cited text (truncated).
    """

    kb_id: str
    document_id: str
    chunk_id: str
    version: str = "1.0"
    content_snippet: str = ""


class CitationTrace(BaseModel):
    """A collection of citations for a single response.

    Args:
        citations (`list[Citation]`): All citations backing the
            response.
    """

    citations: list[Citation] = Field(default_factory=list)

    def add(self, citation: Citation) -> None:
        """Add a citation.

        Args:
            citation (`Citation`): The citation to add.
        """
        self.citations.append(citation)

    def to_metadata(self) -> list[dict]:
        """Serialize to response metadata.

        Returns:
            `list[dict]`: Citation dicts.
        """
        return [c.model_dump() for c in self.citations]
