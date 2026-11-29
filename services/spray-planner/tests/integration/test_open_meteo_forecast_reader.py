"""Adaptador Open-Meteo contra uma resposta gravada (sem rede)."""

import asyncio
import json
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from spray_planner.adapters.outbound.weather.open_meteo import OpenMeteoForecastReader
from spray_planner.application.errors import WeatherUnavailableError
from spray_planner.application.ports.weather_forecast_reader import HourlyForecast
from spray_planner.domain.value_objects.coordinates import Coordinates

RECORDING = Path(__file__).parent / "recordings" / "open_meteo_forecast.json"
BRT = timezone(timedelta(hours=-3))
SIX_AM = datetime(2026, 11, 29, 6, 0, tzinfo=BRT)
CASCAVEL = Coordinates(-24.95, -53.45)


def recorded_payload() -> dict[str, object]:
    payload: dict[str, object] = json.loads(RECORDING.read_text(encoding="utf-8"))
    return payload


def read(
    handler: Callable[[httpx.Request], httpx.Response],
    starts_at: datetime = SIX_AM,
    hours: int = 5,
) -> HourlyForecast:
    async def run() -> HourlyForecast:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            reader = OpenMeteoForecastReader(client, "https://api.open-meteo.test", 5.0)
            return await reader.read_hourly(CASCAVEL, starts_at, hours)

    return asyncio.run(run())


def serve(payload: object, status: int = 200) -> Callable[[httpx.Request], httpx.Response]:
    return lambda request: httpx.Response(status, json=payload)


def test_reads_hours_from_start_with_local_timezone() -> None:
    forecast = read(serve(recorded_payload()))

    assert forecast.timezone == "America/Sao_Paulo"
    assert [hour.starts_at.hour for hour in forecast.hours] == [6, 7, 8, 9, 10]
    assert forecast.hours[0].starts_at == SIX_AM


def test_instant_values_come_from_the_row_and_accumulated_from_the_next() -> None:
    nine_am = read(serve(recorded_payload())).hours[3]

    # Linha das 09h: temperatura, umidade, bulbo úmido e vento.
    assert (nine_am.temperature_c, nine_am.relative_humidity_pct) == (22.0, 81.0)
    assert (nine_am.wet_bulb_c, nine_am.wind_speed_kmh) == (19.5, 11.7)
    # Linha das 10h: chuva, probabilidade e rajada da hora 09h-10h.
    assert (nine_am.precipitation_mm, nine_am.precipitation_probability_pct) == (0.1, 22.0)
    assert nine_am.wind_gust_kmh == 28.4
    assert nine_am.is_day


def test_sends_location_variables_and_units() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json=recorded_payload())

    read(handler, hours=30)

    params = captured[0].url.params
    assert captured[0].url.path == "/v1/forecast"
    assert (params["latitude"], params["longitude"]) == ("-24.95", "-53.45")
    assert params["timezone"] == "auto"
    assert params["forecast_days"] == "3"
    assert "wet_bulb_temperature_2m" in params["hourly"].split(",")


def test_returns_fewer_hours_when_forecast_ends() -> None:
    forecast = read(serve(recorded_payload()), hours=100)

    # 48 linhas a partir de 00h; a última só serve de acumulado da anterior.
    assert len(forecast.hours) == 48 - 6 - 1


def test_missing_required_value_ends_the_series() -> None:
    payload = recorded_payload()
    hourly = payload["hourly"]
    assert isinstance(hourly, dict)
    hourly["wind_speed_10m"][8] = None

    forecast = read(serve(payload))

    assert [hour.starts_at.hour for hour in forecast.hours] == [6, 7]


def test_server_error_is_weather_unavailable() -> None:
    with pytest.raises(WeatherUnavailableError):
        read(serve({"error": True, "reason": "boom"}, status=503))


def test_network_error_is_weather_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timeout", request=request)

    with pytest.raises(WeatherUnavailableError):
        read(handler)


def test_malformed_payload_is_weather_unavailable() -> None:
    with pytest.raises(WeatherUnavailableError):
        read(serve({"timezone": "America/Sao_Paulo"}))
