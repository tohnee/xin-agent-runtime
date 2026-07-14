# -*- coding: utf-8 -*-
"""Phase 0 acceptance: runtime smoke test.

Starts the app with fakeredis storage/bus and a local workspace,
creates an agent/session, and sends a basic chat request via the
Anthropic Messages protocol. Asserts a terminal reply event is
observed.
"""
import json

import pytest

pytestmark = [pytest.mark.acceptance, pytest.mark.asyncio]


class TestRuntimeSmoke:
    """End-to-end runtime smoke test."""

    async def test_runtime_smoke_returns_terminal_event(self, app_client):
        """A basic chat request should produce a terminal event."""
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

        # Should produce at least a message_start and message_stop.
        assert len(events) >= 2
        types = [e.get("type") for e in events]
        assert "message_start" in types
        assert "message_stop" in types
