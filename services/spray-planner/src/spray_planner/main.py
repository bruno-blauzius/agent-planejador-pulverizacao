"""Raiz de composição: o único lugar onde as dependências são montadas.

Executado com `uvicorn spray_planner.main:app`. O agente e a CLI montam seus casos de
uso pelas funções `build_*` daqui, nunca instanciando adaptadores por conta própria.
"""

import logging

import httpx
from fastapi import FastAPI
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langgraph.graph import MessagesState
from langgraph.graph.state import CompiledStateGraph

from spray_planner.adapters.inbound.agent.graph import build_graph
from spray_planner.adapters.inbound.agent.use_cases import AgentUseCases
from spray_planner.adapters.inbound.api.app import create_app
from spray_planner.adapters.outbound.clock import FixedClock, SystemClock
from spray_planner.adapters.outbound.fields.in_memory import InMemoryFieldCatalog
from spray_planner.adapters.outbound.weather.open_meteo import OpenMeteoForecastReader
from spray_planner.adapters.outbound.weather.scenarios import SCENARIO_NOW, ScenarioForecastReader
from spray_planner.application.lifecycle import Lifecycle
from spray_planner.application.ports.clock import Clock
from spray_planner.application.ports.weather_forecast_reader import WeatherForecastReader
from spray_planner.application.use_cases.check_liveness import CheckLiveness
from spray_planner.application.use_cases.check_readiness import CheckReadiness
from spray_planner.application.use_cases.check_startup import CheckStartup
from spray_planner.application.use_cases.find_field_spray_windows import (
    FieldWindowsPolicy,
    FindFieldSprayWindows,
)
from spray_planner.application.use_cases.find_spray_windows import (
    FindSprayWindows,
    FindSprayWindowsPolicy,
)
from spray_planner.application.use_cases.get_last_application import GetLastApplication
from spray_planner.application.use_cases.list_fields import ListFields
from spray_planner.config import Settings
from spray_planner.domain.rules.daylight_rule import DaylightRule
from spray_planner.domain.rules.delta_t_rule import DeltaTRule
from spray_planner.domain.rules.hourly_rule import AllHourlyRules
from spray_planner.domain.rules.rain_rules import RainDuringRule, RainLimits
from spray_planner.domain.rules.wind_rules import GustRule, WindRule


def configure_logging(settings: Settings) -> None:
    """Formato único de log para a API e a CLI."""
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def build_rain_limits(settings: Settings) -> RainLimits:
    """Limites de chuva usados durante e depois da aplicação."""
    return RainLimits(
        block_mm=settings.rain_block_mm,
        block_probability_pct=settings.rain_block_probability_pct,
        attention_probability_pct=settings.rain_attention_probability_pct,
    )


def build_hourly_rule(settings: Settings) -> AllHourlyRules:
    """Regras avaliadas hora a hora, combinadas pela pior aptidão."""
    return AllHourlyRules(
        (
            DeltaTRule(
                ideal_min=settings.delta_t_ideal_min_c,
                ideal_max=settings.delta_t_ideal_max_c,
                marginal_max=settings.delta_t_marginal_max_c,
                restricted_max=settings.delta_t_restricted_max_c,
            ),
            WindRule(min_kmh=settings.wind_min_kmh, max_kmh=settings.wind_max_kmh),
            GustRule(max_kmh=settings.gust_max_kmh),
            RainDuringRule(build_rain_limits(settings)),
            DaylightRule(),
        )
    )


def build_agent_use_cases(settings: Settings, http_client: httpx.AsyncClient) -> AgentUseCases:
    """Casos de uso do agente com o Open-Meteo e o relógio do sistema.

    Talhões e histórico vêm do catálogo em memória até existir o cliente HTTP da API.
    O `http_client` é de quem chama (API ou CLI), que o fecha ao encerrar.
    """
    weather = OpenMeteoForecastReader(
        http_client, settings.weather_base_url, settings.weather_timeout_seconds
    )
    return _agent_use_cases(settings, weather, SystemClock())


def build_agent_use_cases_for_scenario(settings: Settings, scenario_name: str) -> AgentUseCases:
    """Casos de uso sobre um cenário sintético, com o relógio parado (avaliações e demonstração)."""
    return _agent_use_cases(
        settings, ScenarioForecastReader(scenario_name), FixedClock(SCENARIO_NOW)
    )


def _agent_use_cases(
    settings: Settings, weather: WeatherForecastReader, clock: Clock
) -> AgentUseCases:
    catalog = InMemoryFieldCatalog.from_seed()
    find_spray_windows = FindSprayWindows(
        weather=weather,
        clock=clock,
        hourly_rule=build_hourly_rule(settings),
        rain_limits=build_rain_limits(settings),
        policy=FindSprayWindowsPolicy(
            max_days=settings.max_forecast_days,
            default_rain_free_hours=settings.default_rain_free_hours,
            max_rain_free_hours=settings.max_rain_free_hours,
            max_windows=settings.max_windows,
        ),
    )
    return AgentUseCases(
        find_spray_windows=find_spray_windows,
        find_field_spray_windows=FindFieldSprayWindows(
            fields=catalog,
            find_spray_windows=find_spray_windows,
            policy=FieldWindowsPolicy(
                max_fields=settings.max_fields_per_request,
                forecast_cell_degrees=settings.forecast_cell_degrees,
            ),
        ),
        list_fields=ListFields(catalog),
        get_last_application=GetLastApplication(catalog, catalog, clock),
    )


def build_chat_model(settings: Settings) -> BaseChatModel:
    """Modelo do agente, escolhido por `SPRAY_PLANNER_LLM_MODEL` ("<provedor>:<modelo>").

    A chave vem da variável do provedor (ex.: `OPENAI_API_KEY`); o rastro vai para o
    LangSmith quando `LANGSMITH_TRACING=true` (ADR 0023).
    """
    return init_chat_model(settings.llm_model)


def build_agent(settings: Settings, use_cases: AgentUseCases) -> CompiledStateGraph[MessagesState]:
    """Agente pronto para conversar: modelo e ferramentas montados aqui (ADR 0023).

    É o ponto que a CLI, as avaliações e, depois, a API usam. Fase 2: entregar ao grafo
    as ferramentas feitas sobre `use_cases` (`make_tools`, em adapters/inbound/agent).
    """
    del use_cases  # ainda sem ferramentas: o grafo da fase 0 só conversa
    return build_graph(build_chat_model(settings))


def build_app(settings: Settings) -> FastAPI:
    """Compõe casos de uso e adaptadores a partir da configuração."""
    configure_logging(settings)
    lifecycle = Lifecycle()
    return create_app(
        lifecycle=lifecycle,
        liveness=CheckLiveness(),
        startup=CheckStartup(lifecycle),
        # Ainda sem dependências externas; as sondas entram junto com os adaptadores.
        readiness=CheckReadiness(lifecycle, probes=()),
    )


app = build_app(Settings())
