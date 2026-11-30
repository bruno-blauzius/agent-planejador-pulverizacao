"""Raiz de composição: o único lugar onde as dependências são montadas.

Executado com `uvicorn spray_planner.main:app`. O agente e a CLI montam seus casos de
uso pelas funções `build_*` daqui, nunca instanciando adaptadores por conta própria.
"""

import logging
from collections.abc import Mapping

import httpx
from fastapi import FastAPI
from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.base import BaseStore
from langgraph.types import Checkpointer

from spray_planner.adapters.inbound.agent.conversation import AgentFactory, PlannerConversation
from spray_planner.adapters.inbound.agent.graph import (
    AgentGraph,
    build_graph,
    render_screen_context,
    render_system_prompt,
)
from spray_planner.adapters.inbound.agent.tools import make_tools
from spray_planner.adapters.inbound.agent.use_cases import AgentUseCases
from spray_planner.adapters.inbound.api.app import create_app
from spray_planner.adapters.inbound.api.planner import create_planner_router
from spray_planner.adapters.outbound.clock import FixedClock, SystemClock
from spray_planner.adapters.outbound.fields.in_memory import InMemoryFieldCatalog
from spray_planner.adapters.outbound.fields.snapshot import RequestFieldSnapshot
from spray_planner.adapters.outbound.weather.cache import CachedForecastReader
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
from spray_planner.application.use_cases.recommend_application_method import (
    RecommendApplicationMethod,
)
from spray_planner.config import Settings
from spray_planner.domain.entities.field import ProductKind
from spray_planner.domain.rules.crop_method_rule import CropMethodRule
from spray_planner.domain.rules.daylight_rule import DaylightRule
from spray_planner.domain.rules.delta_t_rule import DeltaTRule
from spray_planner.domain.rules.hourly_rule import AllHourlyRules
from spray_planner.domain.rules.rain_rules import RainDuringRule, RainLimits
from spray_planner.domain.rules.wind_rules import GustRule, WindRule
from spray_planner.domain.value_objects.spray_method import SprayMethod

# Limites de clima que um método pode substituir (`SPRAY_PLANNER_METHOD_WEATHER_LIMITS`).
OVERRIDABLE_WEATHER_LIMITS = frozenset(
    {
        "wind_min_kmh",
        "wind_max_kmh",
        "gust_max_kmh",
        "delta_t_ideal_min_c",
        "delta_t_ideal_max_c",
        "delta_t_marginal_max_c",
        "delta_t_restricted_max_c",
    }
)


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


def build_hourly_rule(
    settings: Settings, overrides: Mapping[str, float] | None = None
) -> AllHourlyRules:
    """Regras avaliadas hora a hora, combinadas pela pior aptidão.

    `overrides` troca limites gerais pelos de um método (ex.: vento máximo do drone).
    """
    limits = dict(overrides or {})
    unknown = set(limits) - OVERRIDABLE_WEATHER_LIMITS
    if unknown:
        raise ValueError(f"unknown weather limits: {sorted(unknown)}")

    def limit(name: str) -> float:
        return float(limits.get(name, getattr(settings, name)))

    return AllHourlyRules(
        (
            DeltaTRule(
                ideal_min=limit("delta_t_ideal_min_c"),
                ideal_max=limit("delta_t_ideal_max_c"),
                marginal_max=limit("delta_t_marginal_max_c"),
                restricted_max=limit("delta_t_restricted_max_c"),
            ),
            WindRule(min_kmh=limit("wind_min_kmh"), max_kmh=limit("wind_max_kmh")),
            GustRule(max_kmh=limit("gust_max_kmh")),
            RainDuringRule(build_rain_limits(settings)),
            DaylightRule(),
        )
    )


def build_method_hourly_rules(settings: Settings) -> dict[SprayMethod, AllHourlyRules]:
    """Regras de clima de cada método: as gerais, com os limites próprios do método."""
    unknown = set(settings.method_weather_limits) - {method.value for method in SprayMethod}
    if unknown:
        raise ValueError(f"unknown methods in method_weather_limits: {sorted(unknown)}")
    return {
        method: build_hourly_rule(settings, settings.method_weather_limits.get(method.value))
        for method in SprayMethod
    }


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
    settings: Settings,
    weather: WeatherForecastReader,
    clock: Clock,
    catalog: InMemoryFieldCatalog | RequestFieldSnapshot | None = None,
) -> AgentUseCases:
    catalog = catalog or InMemoryFieldCatalog.from_seed()
    # Um agente consulta a mesma previsão várias vezes (seis métodos, vários talhões).
    cached_weather = CachedForecastReader(weather)
    find_spray_windows = _find_spray_windows(
        settings, cached_weather, clock, build_hourly_rule(settings)
    )
    windows_by_method = {
        method: _find_spray_windows(settings, cached_weather, clock, rule)
        for method, rule in build_method_hourly_rules(settings).items()
    }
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
        recommend_application_method=RecommendApplicationMethod(
            fields=catalog,
            ground=catalog,
            windows_by_method=windows_by_method,
            crop_rule=CropMethodRule(settings.perennial_crop_codes),
            capacity_ha_per_hour={
                SprayMethod(name): capacity
                for name, capacity in settings.method_reference_capacity_ha_per_hour.items()
            },
        ),
        clock=clock,
    )


def _find_spray_windows(
    settings: Settings, weather: WeatherForecastReader, clock: Clock, rule: AllHourlyRules
) -> FindSprayWindows:
    return FindSprayWindows(
        weather=weather,
        clock=clock,
        hourly_rule=rule,
        rain_limits=build_rain_limits(settings),
        policy=FindSprayWindowsPolicy(
            max_days=settings.max_forecast_days,
            default_rain_free_hours=settings.default_rain_free_hours,
            max_rain_free_hours=settings.max_rain_free_hours,
            max_windows=settings.max_windows,
        ),
    )


def build_chat_model(settings: Settings) -> BaseChatModel:
    """Modelo do agente, escolhido por `SPRAY_PLANNER_LLM_MODEL` ("<provedor>:<modelo>").

    A chave vem da variável do provedor (ex.: `OPENAI_API_KEY`); o rastro vai para o
    LangSmith quando `LANGSMITH_TRACING=true` (ADR 0023).
    """
    return init_chat_model(settings.llm_model)


def build_agent(
    settings: Settings,
    use_cases: AgentUseCases,
    checkpointer: Checkpointer | None = None,
    store: BaseStore | None = None,
) -> AgentGraph:
    """Agente pronto para conversar: modelo, ferramentas e prompt montados aqui (ADR 0023).

    É o ponto que a CLI, as avaliações e, depois, a API usam. O "agora" do prompt é lido
    na montagem: quem atende vários pedidos monta um agente por pedido.
    """
    system_prompt = render_system_prompt(
        use_cases.clock.now(), settings.timezone, settings.max_forecast_days
    )
    return build_graph(
        build_chat_model(settings), make_tools(use_cases), system_prompt, checkpointer, store
    )


def build_planner_agent_factory(
    settings: Settings,
    weather: WeatherForecastReader,
    clock: Clock,
    model: BaseChatModel,
    checkpointer: Checkpointer,
) -> AgentFactory:
    """Agente de cada pedido da API: talhões do retrato e prompt com o contexto da tela.

    Modelo, previsão e checkpointer são os mesmos para todos os pedidos (ADR 0026); o
    "agora" do prompt é lido a cada pedido.
    """

    def build(snapshot: RequestFieldSnapshot, product_kind: ProductKind | None) -> AgentGraph:
        use_cases = _agent_use_cases(settings, weather, clock, catalog=snapshot)
        system_prompt = "\n\n".join(
            (
                render_system_prompt(clock.now(), settings.timezone, settings.max_forecast_days),
                render_screen_context(snapshot.fields, product_kind),
            )
        )
        return build_graph(model, make_tools(use_cases), system_prompt, checkpointer)

    return build


def build_app(settings: Settings) -> FastAPI:
    """Compõe casos de uso e adaptadores a partir da configuração.

    A conversa do Planejador só é montada com `SPRAY_PLANNER_INTERNAL_TOKEN`: sem o segredo
    compartilhado com a API, o serviço sobe só com as sondas (e sem exigir chave do modelo).
    """
    configure_logging(settings)
    lifecycle = Lifecycle()
    routers = []
    on_shutdown = []
    if settings.internal_token is not None:
        http_client = httpx.AsyncClient()
        weather = OpenMeteoForecastReader(
            http_client, settings.weather_base_url, settings.weather_timeout_seconds
        )
        factory = build_planner_agent_factory(
            settings, weather, SystemClock(), build_chat_model(settings), InMemorySaver()
        )
        routers.append(create_planner_router(PlannerConversation(factory), settings.internal_token))
        on_shutdown.append(http_client.aclose)
    else:
        logging.getLogger(__name__).info("planner_route.disabled reason=no_internal_token")
    return create_app(
        lifecycle=lifecycle,
        liveness=CheckLiveness(),
        startup=CheckStartup(lifecycle),
        # Ainda sem dependências externas; as sondas entram junto com os adaptadores.
        readiness=CheckReadiness(lifecycle, probes=()),
        routers=routers,
        on_shutdown=on_shutdown,
    )


app = build_app(Settings())
