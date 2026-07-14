# -*- coding: utf-8 -*-
"""OpenAI-compatible chat completions adapter.

Parses OpenAI Chat Completions API requests into XRuntimeRequest
and serializes AgentEvents back into OpenAI stream format
(choices[].delta.content, finish_reason).

Supports:
- POST /v1/chat/completions (streaming + non-streaming)
- POST /v1/responses (basic)
- GET /v1/models (tenant-scoped model list)
"""
from __future__ import annotations

from typing import Any, AsyncGenerator

from ._adapter import ProtocolAdapter
from ._request import ProtocolType, XRuntimeRequest


class OpenAIChatAdapter(ProtocolAdapter):
    """OpenAI Chat Completions adapter.

    Converts ``POST /v1/chat/completions`` requests into
    :class:`XRuntimeRequest` and AgentEvents into OpenAI stream
    chunks.
    """

    @property
    def protocol_type(self) -> ProtocolType:
        """`ProtocolType`: The protocol this adapter handles."""
        return ProtocolType.OPENAI_COMPATIBLE

    async def parse_request(
        self,
        raw: dict[str, Any],
        headers: dict[str, str] | None = None,
    ) -> XRuntimeRequest:
        """Parse an OpenAI chat completions request.

        Args:
            raw (`dict[str, Any]`): The request body.
            headers (`dict[str, str] | None`): Request headers.

        Returns:
            `XRuntimeRequest`: The unified request.
        """
        messages = raw.get("messages", [])
        # Concatenate user messages into a single prompt.
        prompt = ""
        system_prompt = None
        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if isinstance(content, list):
                content = " ".join(
                    b.get("text", "") for b in content if isinstance(b, dict)
                )
            if role == "system":
                system_prompt = content
            elif role == "user":
                prompt = content
                break

        return XRuntimeRequest(
            protocol=ProtocolType.OPENAI_COMPATIBLE,
            prompt=prompt,
            system_prompt=system_prompt,
            metadata={
                "model": raw.get("model"),
                "stream": raw.get("stream", False),
                "temperature": raw.get("temperature"),
                "max_tokens": raw.get("max_tokens"),
            },
        )

    async def serialize_event_stream(
        self,
        events: AsyncGenerator[dict, None],
    ) -> AsyncGenerator[bytes, None]:
        """Serialize AgentEvents into OpenAI stream format.

        Args:
            events (`AsyncGenerator[dict, None]`): AgentEvent stream.

        Yields:
            `bytes`: OpenAI ``data: {...}\\n\\n`` SSE chunks.
        """
        import json

        async for evt in events:
            evt_type = evt.get("type", "")
            if evt_type == "ReplyStartEvent":
                yield self._sse(
                    {
                        "choices": [
                            {"delta": {"role": "assistant"}, "index": 0},
                        ],
                    },
                )
            elif evt_type == "TextBlockDeltaEvent":
                text = evt.get("text", "")
                yield self._sse(
                    {
                        "choices": [
                            {"delta": {"content": text}, "index": 0},
                        ],
                    },
                )
            elif evt_type == "ReplyEndEvent":
                yield self._sse(
                    {
                        "choices": [
                            {
                                "delta": {},
                                "index": 0,
                                "finish_reason": "stop",
                            },
                        ],
                    },
                )
                yield b"data: [DONE]\n\n"
                return
            elif evt_type == "ExceedMaxItersEvent":
                yield self._sse(
                    {
                        "choices": [
                            {
                                "delta": {},
                                "index": 0,
                                "finish_reason": "length",
                            },
                        ],
                    },
                )
                yield b"data: [DONE]\n\n"
                return

    def _sse(self, data: dict) -> bytes:
        """Format a dict as an SSE data line.

        Args:
            data (`dict`): The payload.

        Returns:
            `bytes`: ``data: {...}\\n\\n``.
        """
        import json

        return f"data: {json.dumps(data)}\n\n".encode()

    async def serialize_non_stream(
        self,
        events: list[dict],
    ) -> dict[str, Any]:
        """Serialize events into a non-streaming OpenAI response.

        Args:
            events (`list[dict]`): All AgentEvents.

        Returns:
            `dict[str, Any]`: OpenAI chat completion response.
        """
        text_parts: list[str] = []
        for evt in events:
            if evt.get("type") == "TextBlockDeltaEvent":
                text_parts.append(evt.get("text", ""))
        return {
            "id": "chatcmpl-test",
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "".join(text_parts)},
                    "finish_reason": "stop",
                },
            ],
        }
