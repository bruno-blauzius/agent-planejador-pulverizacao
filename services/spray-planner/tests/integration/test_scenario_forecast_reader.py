"""Cenários sintéticos de previsão: reprodutíveis e fiéis à descrição."""

import asyncio

import pytest

from spray_planner.adapters.outbound.weather.scenarios import (
    SCENARIO_NOW,
    SCENARIOS,
    ScenarioForecastReader,
)
from spray_planner.application.errors import WeatherUnavailableError
from spray_planner.application.ports.weather_forecast_reader import HourlyForecast
from spray_planner.domain.value_objects.coordinates import Coordinates

ANYWHERE = Coordinates(-24.95, -53.45)


def read(name: str, hours: int = 48) -> HourlyForecast:
    return asyncio.run(ScenarioForecastReader(name).read_hourly(ANYWHERE, SCENARIO_NOW, hours))


@pytest.mark.parametrize("name", sorted(set(SCENARIOS) - {"weather_down"}))
def test_every_scenario_is_reproducible_and_hourly(name: str) -> None:
    first, second = read(name), read(name)

    assert first == second
    assert len(first.hours) == 48
    assert first.hours[0].starts_at == SCENARIO_NOW
    assert all(a.ends_at == b.starts_at for a, b in zip(first.hours, first.hours[1:], strict=False))


def test_ideal_week_has_no_rain_and_night_is_marked() -> None:
    hours = read("ideal_week").hours

    assert all(hour.precipitation_mm == 0 for hour in hours)
    assert not hours[0].is_day  # 05h
    assert hours[4].is_day  # 09h


def test_gusty_afternoon_only_on_first_two_days() -> None:
    hours = read("gusty_afternoon", hours=72).hours
    by_day_hour = {(h.starts_at.day, h.starts_at.hour): h for h in hours}

    assert by_day_hour[(1, 14)].wind_gust_kmh == 38.0
    assert by_day_hour[(2, 14)].wind_gust_kmh == 38.0
    assert by_day_hour[(3, 14)].wind_gust_kmh < 20.0


def test_rain_late_afternoon_rains_at_16h_and_17h_of_day_zero() -> None:
    rainy = [h.starts_at.hour for h in read("rain_late_afternoon").hours if h.precipitation_mm]
    assert rainy == [16, 17]


def test_weather_down_raises_unavailable() -> None:
    with pytest.raises(WeatherUnavailableError):
        read("weather_down")


def test_unknown_scenario_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown weather scenario"):
        ScenarioForecastReader("tornado")
