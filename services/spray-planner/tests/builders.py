"""Construtores de dados de teste do domínio, com valores padrão de uma hora perfeita."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from spray_planner.domain.value_objects.hourly_conditions import HourlyConditions

BASE_TIME = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)

PERFECT_HOUR = HourlyConditions(
    starts_at=BASE_TIME,
    temperature_c=24.0,
    relative_humidity_pct=70.0,
    wet_bulb_c=20.0,  # Delta T 4 °C
    wind_speed_kmh=6.0,
    wind_gust_kmh=12.0,
    precipitation_mm=0.0,
    precipitation_probability_pct=0.0,
    is_day=True,
)


def make_hour(offset_hours: int = 0, **overrides: Any) -> HourlyConditions:
    """Hora apta deslocada `offset_hours` de BASE_TIME, com os campos sobrescritos."""
    return replace(PERFECT_HOUR, starts_at=BASE_TIME + timedelta(hours=offset_hours), **overrides)


def make_series(count: int, **overrides: Any) -> list[HourlyConditions]:
    """`count` horas seguidas a partir de BASE_TIME com as mesmas condições."""
    return [make_hour(offset, **overrides) for offset in range(count)]
