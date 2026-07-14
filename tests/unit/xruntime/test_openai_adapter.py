# -*- coding: utf-8 -*-
"""Phase 7 TDD: OpenAI-compatible adapter."""
import json

import pytest

from xruntime._gateway._openai_adapter import OpenAIChatAdapter
from xruntime._gateway._request import ProtocolType


class TestOpenAIAdapter:
    """OpenAI Chat Completions adapter."""

    @pytest.mark.asyncio
    async def test_parse_basic_request(self) -> None:
        """parse_request should extract the user prompt."""
        adapter = OpenAIChatAdapter()
        raw = {
            "model": "gpt-4",
            "messages": [
                {"role": "system", "content": "You are helpful."},
                {"role": "user", "content": "Hello!"},
            ],
            "stream": True,
        }
        request = await adapter.parse_request(raw)
        assert request.protocol == ProtocolType.OPENAI_COMPATIBLE
        assert request.prompt == "Hello!"
        assert request.system_prompt == "You are helpful."

    @pytest.mark.asyncio
    async def test_parse_multimodal_content(self) -> None:
        """parse_request should handle list content."""
        adapter = OpenAIChatAdapter()
        raw = {
            "model": "gpt-4",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Describe this"},
                    ],
                },
            ],
        }
        request = await adapter.parse_request(raw)
        assert request.prompt == "Describe this"

    @pytest.mark.asyncio
    async def test_stream_serialization(self) -> None:
        """serialize_event_stream should produce SSE chunks."""
        adapter = OpenAIChatAdapter()

        async def _events():
            yield {"type": "ReplyStartEvent"}
            yield {"type": "TextBlockDeltaEvent", "text": "Hello"}
            yield {"type": "TextBlockDeltaEvent", "text": " world"}
            yield {"type": "ReplyEndEvent"}

        chunks: list[bytes] = []
        async for chunk in adapter.serialize_event_stream(_events()):
            chunks.append(chunk)

        # Should have: role delta + 2 text deltas + stop + [DONE].
        full = b"".join(chunks)
        assert b"[DONE]" in full
        assert b"finish_reason" in full
        # Parse SSE lines.
        lines = [
            json.loads(line[6:])  # strip "data: "
            for line in full.decode().split("\n")
            if line.startswith("data: ") and "[DONE]" not in line
        ]
        contents = "".join(
            c["choices"][0]["delta"].get("content", "")
            for c in lines
            if c.get("choices")
        )
        assert "Hello world" in contents

    @pytest.mark.asyncio
    async def test_non_stream_response(self) -> None:
        """serialize_non_stream should produce a chat completion."""
        adapter = OpenAIChatAdapter()
        events = [
            {"type": "TextBlockDeltaEvent", "text": "Hello"},
            {"type": "TextBlockDeltaEvent", "text": " world"},
        ]
        result = await adapter.serialize_non_stream(events)
        assert result["object"] == "chat.completion"
        assert result["choices"][0]["message"]["content"] == "Hello world"
        assert result["choices"][0]["finish_reason"] == "stop"

    @pytest.mark.asyncio
    async def test_exceed_max_iters_finish_reason(self) -> None:
        """ExceedMaxIters should produce finish_reason=length."""
        adapter = OpenAIChatAdapter()

        async def _events():
            yield {"type": "ExceedMaxItersEvent"}

        chunks = []
        async for chunk in adapter.serialize_event_stream(_events()):
            chunks.append(chunk)
        full = b"".join(chunks)
        assert b"length" in full
        assert b"[DONE]" in full
