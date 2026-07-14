# -*- coding: utf-8 -*-
"""Phase 0 baseline: create_app public contract freeze.

Verifies that :func:`agentscope.app.create_app` requires storage,
message_bus, and workspace_manager, and accepts
``extra_agent_middlewares`` for extension.
"""
import inspect

import fakeredis.aioredis
import pytest
from asgi_lifespan import LifespanManager

from agentscope.app import create_app
from agentscope.app.storage import RedisStorage, StorageBase
from agentscope.app.message_bus import RedisMessageBus, MessageBus
from agentscope.app.workspace_manager import (
    LocalWorkspaceManager,
    WorkspaceManagerBase,
)


class TestCreateAppContract:
    """create_app public contract."""

    def test_create_app_requires_storage_bus_workspace(self) -> None:
        """Signature should require storage, message_bus, workspace_manager."""
        sig = inspect.signature(create_app)
        params = sig.parameters
        for required in ("storage", "message_bus", "workspace_manager"):
            assert required in params, (
                f"create_app missing required param: {required}"
            )
            assert params[required].default is inspect.Parameter.empty, (
                f"create_app param {required} should be required"
            )
        assert issubclass(params["storage"].annotation, StorageBase) or (
            params["storage"].annotation is StorageBase
        )
        assert issubclass(
            params["message_bus"].annotation,
            MessageBus,
        ) or params["message_bus"].annotation is MessageBus
        assert issubclass(
            params["workspace_manager"].annotation,
            WorkspaceManagerBase,
        ) or (
            params["workspace_manager"].annotation is WorkspaceManagerBase
        )

    def test_create_app_accepts_extra_agent_middlewares(self) -> None:
        """create_app must accept extra_agent_middlewares kwarg."""
        sig = inspect.signature(create_app)
        assert "extra_agent_middlewares" in sig.parameters
        param = sig.parameters["extra_agent_middlewares"]
        assert param.default is None, (
            "extra_agent_middlewares should default to None"
        )

    @pytest.mark.asyncio
    async def test_create_app_builds_fastapi(self, tmp_path) -> None:
        """create_app should return a FastAPI app with a working lifespan."""
        from fastapi import FastAPI

        fr = fakeredis.aioredis.FakeRedis(decode_responses=True)

        class _S(RedisStorage):
            async def __aenter__(self) -> "_S":  # type: ignore[override]
                self._client = fr
                return self

            async def aclose(self) -> None:
                self._client = None

        class _B(RedisMessageBus):
            async def __aenter__(self) -> "_B":  # type: ignore[override]
                self._client = fr
                return self

            async def aclose(self) -> None:
                self._client = None

        app = create_app(
            storage=_S(),
            message_bus=_B(),
            workspace_manager=LocalWorkspaceManager(
                basedir=str(tmp_path / "ws"),
            ),
        )
        assert isinstance(app, FastAPI)
        async with LifespanManager(app):
            assert app.state.chat_service is not None
        await fr.aclose()
