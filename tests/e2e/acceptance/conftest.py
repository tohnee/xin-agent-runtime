# -*- coding: utf-8 -*-
"""Shared fixtures for acceptance tests.

Builds a fakeredis-backed AgentScope app with the XRuntime extension
and a mock chat model so no real API key is required.
"""
from typing import Any, Literal, Type

import fakeredis.aioredis
import httpx
import pytest
from asgi_lifespan import LifespanManager
from pydantic import BaseModel

from agentscope.app import create_app
from agentscope.app.message_bus import RedisMessageBus
from agentscope.app.storage import RedisStorage
from agentscope.app.workspace_manager import LocalWorkspaceManager
from agentscope.credential import CredentialBase, CredentialFactory
from agentscope.message import TextBlock
from agentscope.model import (
    ChatModelBase,
    ChatResponse,
    StructuredResponse,
)

from xruntime._gateway._extension import (
    create_xruntime_extension,
    mount_protocol_adapters,
)
from xruntime._runtime._model_resolver import (
    _extra_credential_classes,
    register_provider,
)


MOCK_REPLY_TEXT = "Hello from XRuntime acceptance mock"


class AcceptanceMockCredential(CredentialBase):
    """Mock credential for acceptance tests."""

    model_config = {"title": "Mock Chat API"}

    type: Literal["acceptance_mock_credential"] = "acceptance_mock_credential"
    api_key: str = "test"

    @classmethod
    def get_chat_model_class(cls) -> Type[ChatModelBase]:
        """Return the mock model class."""
        return AcceptanceMockModel


class AcceptanceMockModel(ChatModelBase):
    """Mock chat model returning a fixed text response."""

    class Parameters(BaseModel):
        """Empty parameters."""

    def __init__(
        self,
        credential: CredentialBase,
        model: str = "mock",
        parameters: "BaseModel | None" = None,
        stream: bool = False,
        **kwargs: Any,
    ) -> None:
        super().__init__(
            credential=credential,
            model=model,
            parameters=parameters or AcceptanceMockModel.Parameters(),
            stream=stream,
            context_size=32768,
        )

    async def _call_api(
        self,
        model_name: str,
        messages: list,
        tools: list | None = None,
        tool_choice: Any = None,
        **kwargs: Any,
    ) -> ChatResponse:
        """Return a single fixed text response."""
        return ChatResponse(
            content=[TextBlock(text=MOCK_REPLY_TEXT)],
            is_last=True,
        )

    async def _call_api_with_structured_output(
        self,
        model_name: str,
        messages: list,
        structured_model: Any,
        **kwargs: Any,
    ) -> StructuredResponse:
        """Return a default structured response."""
        return StructuredResponse(
            content={
                "task_overview": "",
                "current_state": "",
                "important_discoveries": "",
                "next_steps": "",
                "context_to_preserve": "",
            },
        )


# Register the mock provider once for the whole module (guarded against
# double registration when multiple test modules import this conftest).
# Use identity-based check because pydantic models compare by value.
_already_registered = any(
    c is AcceptanceMockCredential for c in CredentialFactory._classes
)
if not _already_registered:
    CredentialFactory.register_credential(AcceptanceMockCredential)
if "mock_chat" not in _extra_credential_classes:
    register_provider("mock_chat", AcceptanceMockCredential)


def _make_storage(fr: fakeredis.aioredis.FakeRedis) -> RedisStorage:
    """Build a fakeredis-backed RedisStorage."""

    class _S(RedisStorage):
        async def __aenter__(self) -> "_S":  # type: ignore[override]
            self._client = fr
            return self

        async def aclose(self) -> None:
            self._client = None

    return _S()


def _make_bus(fr: fakeredis.aioredis.FakeRedis) -> RedisMessageBus:
    """Build a fakeredis-backed RedisMessageBus."""

    class _B(RedisMessageBus):
        async def __aenter__(self) -> "_B":  # type: ignore[override]
            self._client = fr
            return self

        async def aclose(self) -> None:
            self._client = None

    return _B()


@pytest.fixture
async def app_client(monkeypatch, tmp_path):
    """Yield an httpx client against a full AS + XRuntime app."""
    monkeypatch.setenv("XRUNTIME_MODEL_PROVIDER", "mock_chat")
    monkeypatch.setenv("XRUNTIME_MODEL_API_KEY", "test")
    monkeypatch.setenv("XRUNTIME_MODEL_NAME", "mock")

    fr = fakeredis.aioredis.FakeRedis(decode_responses=True)
    storage = _make_storage(fr)
    bus = _make_bus(fr)
    workspace_manager = LocalWorkspaceManager(
        basedir=str(tmp_path / "ws"),
    )

    ext = create_xruntime_extension()
    app = create_app(
        storage=storage,
        message_bus=bus,
        workspace_manager=workspace_manager,
        extra_agent_middlewares=ext["extra_agent_middlewares"],
    )
    mount_protocol_adapters(
        app,
        ext["adapter_registry"],
        config=ext["config"],
        model_resolver=ext["model_resolver"],
    )

    async with LifespanManager(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://test",
            timeout=httpx.Timeout(30.0),
        ) as client:
            yield client

    await fr.aclose()
