"""Cache da previsão e veredito do terreno do catálogo em memória."""

import asyncio
from datetime import timedelta

import pytest

from spray_planner.adapters.outbound.fields.in_memory import InMemoryFieldCatalog
from spray_planner.adapters.outbound.weather.cache import CachedForecastReader
from spray_planner.application.errors import WeatherUnavailableError
from spray_planner.domain.value_objects.coordinates import Coordinates
from spray_planner.domain.value_objects.spray_method import EligibilityVerdict, SprayMethod
from tests.builders import BASE_TIME, make_series
from tests.fakes.weather_forecast_reader import (
    InMemoryWeatherForecastReader,
    UnavailableWeatherForecastReader,
)

POINT = Coordinates(-24.95, -53.45)


def test_same_request_reaches_the_provider_once() -> None:
    inner = InMemoryWeatherForecastReader(make_series(10))
    cached = CachedForecastReader(inner)

    async def run() -> None:
        for _ in range(6):
            await cached.read_hourly(POINT, BASE_TIME, 10)
        await cached.read_hourly(POINT, BASE_TIME, 5)

    asyncio.run(run())

    assert len(inner.requests) == 2


def test_failures_are_not_cached() -> None:
    cached = CachedForecastReader(UnavailableWeatherForecastReader())
    for _ in range(2):
        with pytest.raises(WeatherUnavailableError):
            asyncio.run(cached.read_hourly(POINT, BASE_TIME, 10))


def test_seed_ground_matches_the_terrain_table_for_t3() -> None:
    catalog = InMemoryFieldCatalog.from_seed()
    days = (BASE_TIME.date(), BASE_TIME.date() + timedelta(days=1))

    ground = asyncio.run(catalog.ground_conditions("fld-sr-t3", days))

    assert [day.day for day in ground] == list(days)
    self_propelled = ground[0].eligibility(SprayMethod.SELF_PROPELLED)
    assert self_propelled is not None
    assert (
        self_propelled.verdict,
        self_propelled.reasons,
        self_propelled.area_above_limit_pct,
    ) == (
        EligibilityVerdict.ATTENTION,
        ("slope_restricted",),
        17.0,
    )


def test_unknown_field_has_no_ground_data() -> None:
    catalog = InMemoryFieldCatalog.from_seed()
    assert asyncio.run(catalog.ground_conditions("nope", (BASE_TIME.date(),))) == ()
