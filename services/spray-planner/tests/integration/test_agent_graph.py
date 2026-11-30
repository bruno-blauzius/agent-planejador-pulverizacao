"""Grafo do agente com modelo fake (nunca um LLM real nos testes)."""

import asyncio

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage

from spray_planner.adapters.inbound.agent.graph import build_graph


def test_graph_appends_model_answer_to_conversation() -> None:
    model = GenericFakeChatModel(messages=iter([AIMessage(content="Planejo janelas.")]))
    graph = build_graph(model)

    state = asyncio.run(graph.ainvoke({"messages": [HumanMessage(content="O que você faz?")]}))

    assert [type(message) for message in state["messages"]] == [HumanMessage, AIMessage]
    assert state["messages"][-1].content == "Planejo janelas."
