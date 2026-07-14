# -*- coding: utf-8 -*-
"""Phase 1 acceptance: gateway responses include x-run-id and x-trace-id.

Verifies the Phase 1 completion criterion that gateway responses
carry run and trace correlation headers.
"""
import pytest

pytestmark = [pytest.mark.acceptance, pytest.mark.asyncio]


class TestGatewayHeaders:
    """Gateway correlation headers."""

    async def test_response_includes_run_and_trace_headers(
        self,
        app_client,
    ) -> None:
        """Streaming responses should include x-run-id and x-trace-id."""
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
            run_id = resp.headers.get("x-run-id", "")
            trace_id = resp.headers.get("x-trace-id", "")
            assert run_id, "x-run-id header missing"
            assert trace_id, "x-trace-id header missing"
            assert len(run_id) > 0
            assert len(trace_id) > 0
            # Consume the stream.
            async for _ in resp.aiter_lines():
                pass
