"""FindSprayWindows com fakes das portas (sem rede e sem LLM)."""

import asyncio
from datetime import timedelta

import pytest

from spray_planner.application.dto.spray_windows import (
    FindSprayWindowsInput,
    FindSprayWindowsOutput,
)
from spray_planner.application.errors import PlanningRequestError, WeatherUnavailableError
from spray_planner.application.ports.weather_forecast_reader import WeatherForecastReader
from spray_planner.application.use_cases.find_spray_windows import (
    FindSprayWindows,
    FindSprayWindowsPolicy,
)
from spray_planner.domain.rules.hourly_rule import AllHourlyRules
from spray_planner.domain.rules.rain_rules import RainDuringRule, RainLimits
from spray_planner.domain.rules.wind_rules import GustRule, WindRule
from spray_planner.domain.value_objects.suitability import ReasonCode, SuitabilityLevel
from tests.builders import BASE_TIME, make_hour, make_series
from tests.fakes.weather_forecast_reader import (
    FixedClock,
    InMemoryWeatherForecastReader,
    UnavailableWeatherForecastReader,
)

RAIN = RainLimits(block_mm=0.2, block_probability_pct=60.0, attention_probability_pct=30.0)
RULES = AllHourlyRules((WindRule(3.0, 10.0), GustRule(20.0), RainDuringRule(RAIN)))
POLICY = FindSprayWindowsPolicy(
    max_days=5, default_rain_free_hours=4, max_rain_free_hours=48, max_windows=2
)
CASCAVEL = {"latitude": -24.95, "longitude": -53.45}


def make_use_case(
    reader: WeatherForecastReader, clock: FixedClock | None = None
) -> FindSprayWindows:
    return FindSprayWindows(
        weather=reader,
        clock=clock or FixedClock(BASE_TIME),
        hourly_rule=RULES,
        rain_limits=RAIN,
        policy=POLICY,
    )


def find(
    use_case: FindSprayWindows, days: int = 1, rain_free_hours: int | None = None
) -> FindSprayWindowsOutput:
    request = FindSprayWindowsInput(**CASCAVEL, days=days, rain_free_hours=rain_free_hours)
    return asyncio.run(use_case.execute(request))


def test_good_weather_gives_suitable_windows_split_at_midnight() -> None:
    reader = InMemoryWeatherForecastReader(make_series(28))

    result = find(make_use_case(reader))

    # 24 horas a partir das 06h: 06h-00h e 00h-06h.
    assert [(w.starts_at.hour, w.ends_at.hour) for w in result.windows] == [(6, 0), (0, 6)]
    assert {w.level for w in result.windows} == {SuitabilityLevel.SUITABLE}
    assert result.evaluated_from == BASE_TIME
    assert result.evaluated_until == BASE_TIME + timedelta(hours=24)
    assert result.timezone == "America/Sao_Paulo"


def test_asks_forecast_for_horizon_plus_rain_free_period() -> None:
    reader = InMemoryWeatherForecastReader(make_series(60))

    find(make_use_case(reader), days=2, rain_free_hours=6)

    request = reader.requests[0]
    assert (request.starts_at, request.hours) == (BASE_TIME, 48 + 6)
    assert (request.location.latitude, request.location.longitude) == (-24.95, -53.45)


def test_uses_default_rain_free_hours_when_product_does_not_say() -> None:
    reader = InMemoryWeatherForecastReader(make_series(30))

    result = find(make_use_case(reader))

    assert result.rain_free_hours == 4
    assert reader.requests[0].hours == 24 + 4


def test_starts_at_next_full_hour() -> None:
    reader = InMemoryWeatherForecastReader(make_series(30))
    clock = FixedClock(BASE_TIME - timedelta(minutes=20))

    find(make_use_case(reader, clock))

    assert reader.requests[0].starts_at == BASE_TIME


def test_rain_soon_after_application_removes_hours_and_is_explained() -> None:
    hours = make_series(28)
    hours[3] = make_hour(3, precipitation_mm=5.0)
    reader = InMemoryWeatherForecastReader(hours)

    result = find(make_use_case(reader), rain_free_hours=2)

    first_discarded = result.discarded[0]
    assert first_discarded.dominant_reason.code is ReasonCode.RAIN_AFTER
    assert first_discarded.starts_at == BASE_TIME + timedelta(hours=1)


def test_limits_number_of_windows_and_reports_omitted() -> None:
    hours = make_series(28)
    for gusty in (2, 5, 8):
        hours[gusty] = make_hour(gusty, wind_gust_kmh=40.0)
    reader = InMemoryWeatherForecastReader(hours)

    result = find(make_use_case(reader), rain_free_hours=0)

    # 06-08, 09-11, 12-14, 15-00 e 00-06 (a meia-noite também quebra a janela).
    assert len(result.windows) == 2
    assert result.windows_omitted == 3


def test_short_forecast_ends_evaluation_early() -> None:
    reader = InMemoryWeatherForecastReader(make_series(10))

    result = find(make_use_case(reader), rain_free_hours=0)

    assert result.evaluated_until == BASE_TIME + timedelta(hours=10)


def test_weather_failure_propagates_as_unavailable() -> None:
    with pytest.raises(WeatherUnavailableError):
        find(make_use_case(UnavailableWeatherForecastReader()))


def test_empty_forecast_is_treated_as_unavailable() -> None:
    with pytest.raises(WeatherUnavailableError):
        find(make_use_case(InMemoryWeatherForecastReader([])))


@pytest.mark.parametrize(
    ("days", "rain_free_hours", "latitude"),
    [(0, None, -24.95), (6, None, -24.95), (1, 49, -24.95), (1, -1, -24.95), (1, None, -91.0)],
)
def test_invalid_requests_are_rejected_before_calling_weather(
    days: int, rain_free_hours: int | None, latitude: float
) -> None:
    reader = InMemoryWeatherForecastReader(make_series(30))
    request = FindSprayWindowsInput(
        latitude=latitude, longitude=-53.45, days=days, rain_free_hours=rain_free_hours
    )

    with pytest.raises(PlanningRequestError):
        asyncio.run(make_use_case(reader).execute(request))
    assert reader.requests == []
