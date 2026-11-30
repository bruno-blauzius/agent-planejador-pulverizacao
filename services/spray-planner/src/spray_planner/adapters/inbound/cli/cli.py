"""Conversa com o agente pelo terminal.

Uso (de services/spray-planner, com as chaves do .env da raiz):
    uv run --env-file ../../.env python -m spray_planner.adapters.inbound.cli.cli
    uv run --env-file ../../.env python -m spray_planner.adapters.inbound.cli.cli "pergunta"
    ... cli.cli --scenario gusty_afternoon   (cenários em adapters/outbound/weather/scenarios.py)

Sem pergunta, abre uma conversa (o agente lembra das mensagens anteriores; "sair" encerra).
Com `--scenario`, a previsão vem de um cenário sintético com o relógio parado, como nas
avaliações; sem ele, do Open-Meteo de verdade.
"""

import argparse
import asyncio
import sys
import uuid

import httpx
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore

from spray_planner.adapters.inbound.agent.graph import AgentGraph
from spray_planner.adapters.outbound.weather.scenarios import SCENARIOS
from spray_planner.config import Settings
from spray_planner.main import (
    build_agent,
    build_agent_use_cases,
    build_agent_use_cases_for_scenario,
    configure_logging,
)

EXIT_WORDS = {"sair", "exit", "quit"}
EXAMPLE_QUESTION = "Quando posso pulverizar os talhões de soja amanhã?"


async def ask(agent: AgentGraph, thread_id: str, question: str) -> str:
    """Envia uma mensagem na conversa `thread_id` e devolve o texto da resposta."""
    state = await agent.ainvoke(
        {"messages": [HumanMessage(content=question)]},
        config={"configurable": {"thread_id": thread_id}},
    )
    return str(state["messages"][-1].text)


async def converse(agent: AgentGraph, question: str | None) -> None:
    """Uma pergunta só, ou uma conversa até o usuário sair."""
    thread_id = str(uuid.uuid4())
    if question:
        print(await ask(agent, thread_id, question))
        return
    print(f'Planejador de pulverização. Ex.: "{EXAMPLE_QUESTION}". Digite "sair" para encerrar.')
    while True:
        try:
            text = (await asyncio.to_thread(input, "\nvocê> ")).strip()
        except EOFError:
            return
        if text.casefold() in EXIT_WORDS:
            return
        if text:
            print(f"\nagente> {await ask(agent, thread_id, text)}")


async def run(question: str | None, scenario: str | None) -> None:
    """Monta o agente (cenário ou previsão real) e conversa."""
    settings = Settings()
    configure_logging(settings)
    checkpointer = InMemorySaver()
    store = InMemoryStore()
    if scenario:
        use_cases = build_agent_use_cases_for_scenario(settings, scenario)
        await converse(build_agent(settings, use_cases, checkpointer, store), question)
        return
    async with httpx.AsyncClient() as http_client:
        use_cases = build_agent_use_cases(settings, http_client)
        await converse(build_agent(settings, use_cases, checkpointer, store), question)


def main() -> None:
    """Lê os argumentos e inicia a conversa."""
    parser = argparse.ArgumentParser(description="Conversa com o planejador de pulverização.")
    parser.add_argument("question", nargs="*", help="pergunta única (sem ela, abre a conversa)")
    parser.add_argument(
        "--scenario", choices=sorted(SCENARIOS), help="previsão sintética, com o relógio parado"
    )
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        # No Windows, a saída redirecionada não é UTF-8 por padrão e os acentos se perdem.
        sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(run(" ".join(args.question) or None, args.scenario))


if __name__ == "__main__":
    main()
