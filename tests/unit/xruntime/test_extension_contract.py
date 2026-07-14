# -*- coding: utf-8 -*-
"""Phase 0 baseline: XRuntime extension contract freeze.

Verifies that :func:`create_xruntime_extension` registers all three
default protocol adapters and returns a middleware factory usable by
``agentscope.app.create_app``.
"""
import inspect

import pytest

from xruntime._gateway._extension import (
    _default_adapters,
    create_xruntime_extension,
)
from xruntime._gateway._adapter import AdapterRegistry
from xruntime._gateway._request import ProtocolType


class TestExtensionContract:
    """create_xruntime_extension public contract."""

    def test_default_adapters_registered(self) -> None:
        """The default registry should contain all three adapters."""
        registry: AdapterRegistry = _default_adapters()
        assert registry.get(ProtocolType.ANTHROPIC) is not None
        assert registry.get(ProtocolType.CLAUDE_CODE) is not None
        assert registry.get(ProtocolType.OPENCODE) is not None

    def test_extension_returns_middleware_factory(self) -> None:
        """Extension dict should expose a callable middleware factory."""
        ext = create_xruntime_extension()
        assert "extra_agent_middlewares" in ext
        factory = ext["extra_agent_middlewares"]
        assert callable(factory), "middleware factory must be callable"
        sig = inspect.signature(factory)
        # Factory receives (user_id, agent_id, session_id).
        for required in ("user_id", "agent_id", "session_id"):
            assert required in sig.parameters, (
                f"factory missing param: {required}"
            )

    @pytest.mark.asyncio
    async def test_middleware_factory_returns_list(self) -> None:
        """Calling the factory should yield a list of middlewares."""
        ext = create_xruntime_extension()
        factory = ext["extra_agent_middlewares"]
        middlewares = await factory("u1", "a1", "s1")
        assert isinstance(middlewares, list)
        assert len(middlewares) >= 1
        from agentscope.middleware import MiddlewareBase

        for mw in middlewares:
            assert isinstance(mw, MiddlewareBase)

    def test_extension_returns_adapter_registry(self) -> None:
        """Extension dict should expose the adapter registry."""
        ext = create_xruntime_extension()
        assert "adapter_registry" in ext
        assert isinstance(ext["adapter_registry"], AdapterRegistry)
