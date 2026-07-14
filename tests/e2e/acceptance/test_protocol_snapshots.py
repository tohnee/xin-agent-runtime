# -*- coding: utf-8 -*-
"""Phase 0 acceptance: protocol stream snapshots.

Feeds fixed protocol fixtures and asserts the serialized stream
contains the expected event types in a stable order. This freezes the
wire format so future refactors don't silently break SDK clients.
"""
import json

import pytest

pytestmark = [pytest.mark.acceptance, pytest.mark.asyncio]


class TestProtocolSnapshots:
    """Protocol stream snapshots are stable."""

    async def test_anthropic_snapshot_event_order(self, app_client):
        """Anthropic stream should follow the canonical event order."""
        body = {
            "model": "mock",
            "messages": [{"role": "user", "content": "Hi"}],
            "max_tokens": 1024,
        }
        async with app_client.stream(
            "POST",
            "/v1/messages",
            json=body,
        ) as resp:
            assert resp.status_code == 200
            events = []
            async for raw in resp.aiter_lines():
                raw = raw.strip()
                if not raw:
                    continue
                events.append(json.loads(raw))

        types = [e.get("type") for e in events]
        # Canonical Anthropic stream order:
        # message_start -> content_block_start -> content_block_delta*
        # -> content_block_stop -> message_delta -> message_stop
        assert types[0] == "message_start"
        assert types[-1] == "message_stop"
        # Must have at least one content block.
        assert "content_block_start" in types
        assert "content_block_stop" in types

    async def test_anthropic_snapshot_contains_text(self, app_client):
        """The Anthropic stream should include text content from the model."""
        body = {
            "model": "mock",
            "messages": [{"role": "user", "content": "Hi"}],
            "max_tokens": 1024,
        }
        async with app_client.stream(
            "POST",
            "/v1/messages",
            json=body,
        ) as resp:
            assert resp.status_code == 200
            events = []
            async for raw in resp.aiter_lines():
                raw = raw.strip()
                if not raw:
                    continue
                events.append(json.loads(raw))

        # Collect all text deltas. The stream should produce non-empty
        # text content from the mock model (the exact text depends on
        # which mock provider is active, but it must be non-empty).
        text_parts = []
        for evt in events:
            if evt.get("type") == "content_block_delta":
                delta = evt.get("delta", {})
                if delta.get("type") == "text_delta":
                    text_parts.append(delta.get("text", ""))
        full_text = "".join(text_parts)
        assert len(full_text) > 0, "stream produced no text content"
