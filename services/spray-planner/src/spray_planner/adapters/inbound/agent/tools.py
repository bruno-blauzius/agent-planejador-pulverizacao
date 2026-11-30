"""Ferramentas do agente: validam a entrada, chamam um caso de uso e serializam a saída.

Nenhuma regra de negócio aqui (CLAUDE.md, regra 3 dos agentes). Erros tratados da
aplicação viram uma saída `{"error": ...}` que o prompt manda comunicar com honestidade;
qualquer outro erro sobe, para não esconder defeito.
"""

from collections.abc import Awaitable, Callable
from typing import Any

from langchain_core.tools import BaseTool, StructuredTool

from spray_planner.adapters.inbound.agent import serialization
from spray_planner.adapters.inbound.agent.prompt_files import load_prompt
from spray_planner.adapters.inbound.agent.schemas import (
    FieldWindowsArgs,
    LastApplicationArgs,
    ListFieldsArgs,
    MethodRecommendationArgs,
    PointWindowsArgs,
)
from spray_planner.adapters.inbound.agent.use_cases import AgentUseCases
from spray_planner.application.dto.fields import FindFieldSprayWindowsInput, ListFieldsInput
from spray_planner.application.dto.methods import RecommendApplicationMethodInput
from spray_planner.application.dto.spray_windows import FindSprayWindowsInput
from spray_planner.application.errors import (
    FieldNotFoundError,
    PlanningRequestError,
    WeatherUnavailableError,
)

ToolResult = dict[str, Any]


def make_tools(use_cases: AgentUseCases) -> list[BaseTool]:
    """As ferramentas do planejador, sobre casos de uso já montados."""

    async def find_spray_windows(
        latitude: float, longitude: float, days: int, rain_free_hours: int | None = None
    ) -> str:
        request = FindSprayWindowsInput(latitude, longitude, days, rain_free_hours)

        async def call() -> ToolResult:
            output = await use_cases.find_spray_windows.execute(request)
            return serialization.spray_windows(output)

        return await _run(call)

    async def find_field_spray_windows(
        field_ids: list[str], days: int, rain_free_hours: int | None = None
    ) -> str:
        request = FindFieldSprayWindowsInput(tuple(field_ids), days, rain_free_hours)

        async def call() -> ToolResult:
            output = await use_cases.find_field_spray_windows.execute(request)
            return serialization.field_spray_windows(output)

        return await _run(call)

    async def list_fields(
        farm: str | None = None, crop: str | None = None, name: str | None = None
    ) -> str:
        async def call() -> ToolResult:
            output = await use_cases.list_fields.execute(ListFieldsInput(farm, crop, name))
            return serialization.fields(output)

        return await _run(call)

    async def get_last_application(field_id: str) -> str:
        async def call() -> ToolResult:
            output = await use_cases.get_last_application.execute(field_id)
            return serialization.last_application(output)

        return await _run(call)

    async def recommend_application_method(
        field_id: str, days: int, rain_free_hours: int | None = None
    ) -> str:
        request = RecommendApplicationMethodInput(field_id, days, rain_free_hours)

        async def call() -> ToolResult:
            output = await use_cases.recommend_application_method.execute(request)
            return serialization.method_recommendation(output)

        return await _run(call)

    return [
        _tool("find_spray_windows", find_spray_windows, PointWindowsArgs),
        _tool("find_field_spray_windows", find_field_spray_windows, FieldWindowsArgs),
        _tool("list_fields", list_fields, ListFieldsArgs),
        _tool("get_last_application", get_last_application, LastApplicationArgs),
        _tool(
            "recommend_application_method",
            recommend_application_method,
            MethodRecommendationArgs,
        ),
    ]


def _tool(
    name: str, coroutine: Callable[..., Awaitable[str]], args_schema: type[Any]
) -> StructuredTool:
    return StructuredTool.from_function(
        coroutine=coroutine,
        name=name,
        description=load_prompt(f"tools/{name}.md"),
        args_schema=args_schema,
    )


async def _run(call: Callable[[], Awaitable[ToolResult]]) -> str:
    """Executa o caso de uso e traduz os erros tratados para o modelo."""
    try:
        return serialization.to_json(await call())
    except WeatherUnavailableError:
        return serialization.to_json(
            serialization.error(
                "weather_unavailable", "A previsão do tempo está indisponível no momento."
            )
        )
    except FieldNotFoundError as missing:
        return serialization.to_json(
            serialization.error(
                "field_not_found",
                "Talhão não encontrado.",
                missing_ids=list(missing.missing_ids),
            )
        )
    except PlanningRequestError as invalid:
        return serialization.to_json(serialization.error("invalid_request", str(invalid)))
