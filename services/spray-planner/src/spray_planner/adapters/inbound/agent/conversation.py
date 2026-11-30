"""Uma mensagem da conversa do Planejador, vinda da API (ADR 0026).

Monta o agente do pedido (talhões do retrato), envia a mensagem na conversa e devolve o
texto e as fontes consultadas. As fontes vêm das ferramentas que de fato rodaram nesta
mensagem, por um mapeamento fixo, nunca do texto do modelo.
"""

import json
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from langchain_core.messages import BaseMessage, HumanMessage, ToolMessage

from spray_planner.adapters.inbound.agent.graph import AgentGraph
from spray_planner.adapters.outbound.fields.snapshot import RequestFieldSnapshot
from spray_planner.application.errors import WeatherUnavailableError
from spray_planner.domain.entities.field import ProductKind

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ConsultedSource:
    """Fonte que o agente consultou ("O agente consultou" na tela)."""

    kind: str
    title: str
    detail: str


@dataclass(frozen=True)
class AgentReply:
    """Texto da resposta e fontes consultadas, na ordem em que foram usadas."""

    text: str
    consulted: tuple[ConsultedSource, ...]


class AgentUnavailableError(Exception):
    """O modelo falhou ou não respondeu; a API responde `502 agent_unavailable`."""


WEATHER = ConsultedSource("weather", "Previsão do tempo", "Open-Meteo · hora a hora")
CONDITIONS = ConsultedSource(
    "conditions", "Condições de aplicação", "Delta T, vento, rajada, chuva e luz do dia"
)
GROUND = ConsultedSource(
    "conditions", "Relevo e solo do talhão", "Trafegabilidade por método, calculada pela API"
)
CAPACITY = ConsultedSource(
    "operational_capacity", "Capacidade por método", "Rendimento de referência por tipo de método"
)

# Ferramenta → fontes que ela consulta (as de talhões e histórico não aparecem na tela).
SOURCES_BY_TOOL: dict[str, tuple[ConsultedSource, ...]] = {
    "find_spray_windows": (WEATHER, CONDITIONS),
    "find_field_spray_windows": (WEATHER, CONDITIONS),
    "recommend_application_method": (WEATHER, CONDITIONS, GROUND, CAPACITY),
}

AgentFactory = Callable[[RequestFieldSnapshot, ProductKind | None], AgentGraph]


class PlannerConversation:
    """Responde uma mensagem numa conversa identificada por `thread_id`."""

    def __init__(self, build_agent: AgentFactory) -> None:
        self._build_agent = build_agent

    async def reply(
        self,
        thread_id: str,
        text: str,
        snapshot: RequestFieldSnapshot,
        product_kind: ProductKind | None,
    ) -> AgentReply:
        """Resposta do agente.

        Levanta `WeatherUnavailableError` se alguma ferramenta ficou sem previsão (a resposta
        honesta do modelo não basta: o contrato pede o erro) e `AgentUnavailableError` se o
        modelo falhar.
        """
        agent = self._build_agent(snapshot, product_kind)
        try:
            state = await agent.ainvoke(
                {"messages": [HumanMessage(content=text)]},
                config={"configurable": {"thread_id": thread_id}},
            )
        except Exception as failure:
            # Falhas do provedor do modelo têm tipos de cada SDK; todas viram o mesmo erro.
            logger.exception("planner_agent.failed")
            raise AgentUnavailableError(str(failure)) from failure

        turn = _current_turn(state["messages"])
        if "weather_unavailable" in _tool_errors(turn):
            raise WeatherUnavailableError("a tool could not read the weather forecast")
        return AgentReply(text=str(turn[-1].text), consulted=_consulted(turn))


def _current_turn(messages: Sequence[BaseMessage]) -> Sequence[BaseMessage]:
    """Mensagens desta rodada: as que vieram depois da última mensagem do usuário."""
    last_human = max(i for i, message in enumerate(messages) if isinstance(message, HumanMessage))
    return messages[last_human + 1 :]


def _tool_errors(turn: Sequence[BaseMessage]) -> set[str]:
    errors = set()
    for message in turn:
        if not isinstance(message, ToolMessage):
            continue
        try:
            payload = json.loads(str(message.content))
        except json.JSONDecodeError:
            continue  # saída que não é JSON não é um erro tratado das nossas ferramentas
        if isinstance(payload, dict) and isinstance(payload.get("error"), str):
            errors.add(payload["error"])
    return errors


def _consulted(turn: Sequence[BaseMessage]) -> tuple[ConsultedSource, ...]:
    sources: list[ConsultedSource] = []
    for message in turn:
        if isinstance(message, ToolMessage):
            for source in SOURCES_BY_TOOL.get(message.name or "", ()):
                if source not in sources:
                    sources.append(source)
    return tuple(sources)
