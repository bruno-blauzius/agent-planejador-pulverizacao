"""Conversa de uma pergunta com o agente pelo terminal.

Uso (de services/spray-planner, com as chaves do .env da raiz):
    uv run --env-file ../../.env python -m spray_planner.adapters.inbound.cli.cli "pergunta"
"""

import asyncio
import sys

from langchain_core.messages import HumanMessage

from spray_planner.adapters.inbound.agent.graph import build_graph
from spray_planner.config import Settings
from spray_planner.main import build_chat_model, configure_logging

DEFAULT_QUESTION = "Posso aplicar hoje, as 22 horas no ponto -49.2306413, -25.3675732"


async def ask(question: str) -> str:
    """Envia a pergunta ao agente e devolve o texto da última mensagem."""
    settings = Settings()
    configure_logging(settings)
    graph = build_graph(build_chat_model(settings))
    state = await graph.ainvoke({"messages": [HumanMessage(content=question)]})
    return str(state["messages"][-1].text)


def main() -> None:
    """Pergunta vinda dos argumentos, ou uma pergunta padrão."""
    question = " ".join(sys.argv[1:]) or DEFAULT_QUESTION
    print(asyncio.run(ask(question)))


if __name__ == "__main__":
    main()
