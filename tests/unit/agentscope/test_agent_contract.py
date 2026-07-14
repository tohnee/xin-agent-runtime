# -*- coding: utf-8 -*-
"""Phase 0 baseline: Agent public contract freeze.

Verifies that the :class:`agentscope.agent.Agent` constructor signature
and reply stream behavior remain stable before invasive refactors.
"""
import inspect

import pytest

from agentscope.agent import Agent
from agentscope.message import Msg, UserMsg


class TestAgentConstructorContract:
    """Agent constructor keeps its public contract."""

    def test_agent_constructor_keeps_public_contract(self) -> None:
        """Constructor should accept the documented keyword set."""
        sig = inspect.signature(Agent.__init__)
        params = set(sig.parameters.keys())
        # Required + optional public kwargs (excluding ``self``).
        expected = {
            "name",
            "system_prompt",
            "model",
            "toolkit",
            "middlewares",
            "state",
            "offloader",
            "model_config",
            "context_config",
            "react_config",
        }
        assert expected.issubset(params), (
            f"Agent constructor missing params: {expected - params}"
        )

    def test_agent_constructor_accepts_minimal_args(self) -> None:
        """Agent can be built with name + system_prompt + model only."""
        from tests.utils import MockModel

        agent = Agent(
            name="contract-agent",
            system_prompt="You are a contract test agent.",
            model=MockModel(),
        )
        assert agent.name == "contract-agent"
        assert agent._system_prompt == "You are a contract test agent."
        assert agent.model is not None


class TestAgentReplyStreamContract:
    """Agent.reply_stream yields AgentEvent instances."""

    @pytest.mark.asyncio
    async def test_agent_reply_stream_yields_events(self) -> None:
        """reply_stream should yield AgentEvent objects."""
        from tests.utils import MockModel
        from agentscope.model import ChatResponse, ChatUsage
        from agentscope.message import TextBlock

        response = ChatResponse(
            content=[TextBlock(text="hello")],
            is_last=True,
            usage=ChatUsage(
                input_tokens=1,
                output_tokens=1,
                time=0.01,
            ),
        )
        model = MockModel()
        model.set_responses([response])

        agent = Agent(
            name="contract-agent",
            system_prompt="You are helpful.",
            model=model,
        )

        events = []
        async for evt in agent.reply_stream(UserMsg(name="u", content="hi")):
            events.append(evt)

        # The stream must produce at least one event and terminate.
        assert len(events) >= 1, "reply_stream produced no events"
        # The final event must be a ReplyEndEvent (terminal).
        from agentscope.event import ReplyEndEvent

        assert isinstance(events[-1], ReplyEndEvent), (
            "reply_stream did not terminate with ReplyEndEvent"
        )
