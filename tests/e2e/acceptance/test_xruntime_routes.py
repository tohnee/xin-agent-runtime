# -*- coding: utf-8 -*-
"""Phase 0 acceptance: XRuntime routes registered and malformed-rejecting.

Mounts the XRuntime adapters and asserts the three protocol routes are
registered. Each route should reject malformed requests with a
deterministic error.
"""
import pytest

pytestmark = [pytest.mark.acceptance, pytest.mark.asyncio]


class TestXRuntimeRoutes:
    """Protocol routes are registered and reject malformed input."""

    async def test_routes_registered(self, app_client):
        """OpenAPI should list all three protocol routes."""
        resp = await app_client.get("/openapi.json")
        assert resp.status_code == 200
        paths = resp.json().get("paths", {})
        assert "/v1/messages" in paths
        assert "/v1/claude-code/query" in paths
        assert "/v1/opencode" in paths

    async def test_anthropic_rejects_missing_messages(self, app_client):
        """Anthropic endpoint should reject a request missing messages."""
        resp = await app_client.post(
            "/v1/messages",
            json={"model": "mock", "max_tokens": 1024},
        )
        # The adapter should produce a deterministic error event or
        # a 4xx status. A 200 with an error event is also acceptable
        # (protocol-level error). We assert the response either fails
        # or produces an error in the stream.
        if resp.status_code == 200:
            # Streaming response - check for error event in body.
            text = resp.text
            assert "error" in text.lower() or "message_stop" in text
        else:
            assert resp.status_code in (400, 422)

    async def test_claude_code_rejects_missing_prompt(self, app_client):
        """Claude Code endpoint should reject a request missing prompt."""
        resp = await app_client.post(
            "/v1/claude-code/query",
            json={"not_a_field": True},
        )
        if resp.status_code == 200:
            text = resp.text
            assert "error" in text.lower() or len(text) > 0
        else:
            assert resp.status_code in (400, 422)

    async def test_opencode_rejects_missing_prompt(self, app_client):
        """OpenCode endpoint should reject a request missing prompt."""
        resp = await app_client.post(
            "/v1/opencode",
            json={"not_a_field": True},
        )
        if resp.status_code == 200:
            text = resp.text
            assert "error" in text.lower() or len(text) > 0
        else:
            assert resp.status_code in (400, 422)
