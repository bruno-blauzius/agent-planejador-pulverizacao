"""Raiz de composição: o único lugar onde as dependências são montadas.

Executado com `uvicorn spray_planner.main:app`. O agente e a CLI montam seus casos de
uso pelas funções `build_*` daqui, nunca instanciando adaptadores por conta própria.
"""

import logging

import httpx
from fastapi import FastAPI

from spray_planner.adapters.inbound.api.app import create_app
from spray_planner.adapters.outbound.clock import SystemClock
from spray_planner.adapters.outbound.weather.open_meteo import OpenMeteoForecastReader
from spray_planner.application.lifecycle import Lifecycle
from spray_planner.application.use_cases.check_liveness import CheckLiveness
from spray_planner.application.use_cases.check_readiness import CheckReadiness
from spray_planner.application.use_cases.check_startup import CheckStartup
from spray_planner.application.use_cases.find_spray_windows import (
    FindSprayWindows,
    FindSprayWindowsPolicy,
)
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


def build_find_spray_windows(
    settings: Settings, http_client: httpx.AsyncClient
) -> FindSprayWindows:
    """Caso de uso das janelas, com o Open-Meteo e o relógio do sistema.

    O `http_client` é de quem chama (API ou CLI), que o fecha ao encerrar.
    """
    return FindSprayWindows(
        weather=OpenMeteoForecastReader(
            http_client, settings.weather_base_url, settings.weather_timeout_seconds
        ),
        clock=SystemClock(),
        hourly_rule=build_hourly_rule(settings),
        rain_limits=build_rain_limits(settings),
        policy=FindSprayWindowsPolicy(
            max_days=settings.max_forecast_days,
            default_rain_free_hours=settings.default_rain_free_hours,
            max_rain_free_hours=settings.max_rain_free_hours,
            max_windows=settings.max_windows,
        ),
    )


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
