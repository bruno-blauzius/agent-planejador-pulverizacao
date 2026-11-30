"""Grafo do agente do planejador: modelo, ferramentas, prompt de sistema e memória.

Usa o agente pronto do LangChain 1.x (`create_agent`), que roda num grafo do LangGraph
(ADR 0023). O prompt fica em `prompts/system.md`; aqui só se preenche o "agora".
"""

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool
from langgraph.graph.state import CompiledStateGraph
from langgraph.store.base import BaseStore
from langgraph.types import Checkpointer

from spray_planner.adapters.inbound.agent.prompt_files import load_prompt
from spray_planner.adapters.inbound.agent.serialization import WEEKDAYS
from spray_planner.domain.entities.field import Field, ProductKind

AgentGraph = CompiledStateGraph[Any, Any, Any, Any]

# Nome do tipo de produto como o usuário o vê na tela.
PRODUCT_KIND_LABELS = {
    ProductKind.FUNGICIDE: "fungicida",
    ProductKind.INSECTICIDE: "inseticida",
    ProductKind.HERBICIDE: "herbicida",
    ProductKind.FOLIAR: "foliar",
    ProductKind.OTHER: "outro",
}


def render_system_prompt(now: datetime, timezone: str, max_forecast_days: int) -> str:
    """Prompt de sistema com o instante atual (no fuso do produto) e o horizonte configurado."""
    local = now.astimezone(ZoneInfo(timezone))
    moment = f"{WEEKDAYS[local.weekday()]}, {local:%d/%m/%Y}, {local:%H:%M} ({timezone})"
    return (
        load_prompt("system.md")
        .replace("{now}", moment)
        .replace("{max_days}", str(max_forecast_days))
    )


def render_screen_context(fields: Sequence[Field], product_kind: ProductKind | None) -> str:
    """Seção do prompt com os talhões e o produto selecionados no Planejador (ADR 0026)."""
    lines = "\n".join(
        f"- {field.name} (id `{field.id}`), {field.crop.name}, {_area(field.area_ha)} ha, "
        f"{field.farm_name}"
        for field in fields
    )
    product = PRODUCT_KIND_LABELS[product_kind] if product_kind else "não informado"
    return load_prompt("screen_context.md").replace("{fields}", lines).replace("{product}", product)


def _area(area_ha: Decimal) -> str:
    return f"{area_ha.normalize():f}".replace(".", ",")


def build_graph(
    model: BaseChatModel,
    tools: Sequence[BaseTool],
    system_prompt: str,
    checkpointer: Checkpointer | None = None,
    store: BaseStore | None = None,
) -> AgentGraph:
    """Monta o agente com o que a raiz de composição entrega.

    Com `checkpointer`, a conversa continua entre chamadas que usem o mesmo
    `thread_id` (`config={"configurable": {"thread_id": ...}}`). O `store` é a memória
    de longo prazo, compartilhada entre conversas, que as ferramentas leem pelo runtime.
    """
    return create_agent(
        model,
        tools=list(tools),
        system_prompt=system_prompt,
        checkpointer=checkpointer,
        store=store,
    )
