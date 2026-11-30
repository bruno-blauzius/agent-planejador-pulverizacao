"""Construtores de dados de teste do domínio, com valores padrão de uma hora perfeita."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from spray_planner.domain.entities.field import CropRef, Field
from spray_planner.domain.value_objects.coordinates import Coordinates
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


def make_field(
    field_id: str = "f1",
    name: str = "T1",
    crop: tuple[str, str] = ("soybean", "Soja"),
    area_ha: str = "40",
    latitude: float = -24.95,
    longitude: float = -53.45,
    farm: tuple[str, str] = ("farm-a", "Fazenda A"),
    block: str | None = None,
) -> Field:
    """Talhão de teste com valores padrão razoáveis."""
    return Field(
        id=field_id,
        farm_id=farm[0],
        farm_name=farm[1],
        name=name,
        block=block,
        crop=CropRef(*crop),
        area_ha=Decimal(area_ha),
        location=Coordinates(latitude, longitude),
    )
