"""Agente montado com create_agent, com um modelo fake que chama ferramentas (sem LLM real)."""

import asyncio
import json
from collections.abc import Callable, Iterator, Sequence
from typing import Any

from langchain_core.language_models import LanguageModelInput
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool

from spray_planner.adapters.inbound.agent.graph import build_graph, render_system_prompt
from spray_planner.adapters.inbound.agent.tools import make_tools
from spray_planner.adapters.outbound.weather.scenarios import SCENARIO_NOW
from spray_planner.config import Settings
from spray_planner.main import build_agent_use_cases_for_scenario


class ToolCallingFakeModel(GenericFakeChatModel):
    """Modelo roteirizado que aceita `bind_tools`, como os modelos reais."""

    def bind_tools(
        self, tools: Sequence[dict[str, Any] | type | Callable[..., Any] | BaseTool], **kwargs: Any
    ) -> Runnable[LanguageModelInput, BaseMessage]:
        return self


def scripted(*messages: AIMessage) -> ToolCallingFakeModel:
    script: Iterator[AIMessage] = iter(messages)
    return ToolCallingFakeModel(messages=script)


def test_agent_calls_tool_and_answers_with_its_result() -> None:
    use_cases = build_agent_use_cases_for_scenario(Settings(), "ideal_week")
    model = scripted(
        AIMessage(
            content="",
            tool_calls=[{"name": "list_fields", "args": {"crop": "soja"}, "id": "call-1"}],
        ),
        AIMessage(content="Você tem T1, T2 e T3 de soja, 135,5 ha."),
    )
    agent = build_graph(model, make_tools(use_cases), "prompt de teste")

    state = asyncio.run(agent.ainvoke({"messages": [HumanMessage(content="Talhões de soja?")]}))

    tool_message = next(m for m in state["messages"] if isinstance(m, ToolMessage))
    payload = json.loads(str(tool_message.content))
    assert payload["count"] == 3
    assert payload["total_area_ha"] == 135.5
    assert state["messages"][-1].content == "Você tem T1, T2 e T3 de soja, 135,5 ha."


def test_system_prompt_has_now_and_horizon_filled() -> None:
    prompt = render_system_prompt(SCENARIO_NOW, "America/Sao_Paulo", 5)

    assert "terça-feira, 01/12/2026, 05:00 (America/Sao_Paulo)" in prompt
    assert "{now}" not in prompt
    assert "{max_days}" not in prompt
    assert "use 5, que é o máximo" in prompt
