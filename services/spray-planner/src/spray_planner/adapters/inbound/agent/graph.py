"""Grafo do agente do planejador.

Fase 0: um único nó que repassa a conversa ao modelo. As ferramentas e o prompt de
sistema entram na fase 2 (ADR 0023).
"""

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph


def build_graph(model: BaseChatModel) -> CompiledStateGraph[MessagesState]:
    """Monta o grafo com o modelo recebido da raiz de composição."""

    async def chat_model_node(state: MessagesState) -> dict[str, list[BaseMessage]]:
        """Envia o histórico ao modelo e devolve só a resposta (update do estado)."""
        response = await model.ainvoke(state["messages"])
        return {"messages": [response]}

    builder = StateGraph(MessagesState)
    builder.add_node("chat_model", chat_model_node)
    builder.add_edge(START, "chat_model")
    builder.add_edge("chat_model", END)
    return builder.compile()
