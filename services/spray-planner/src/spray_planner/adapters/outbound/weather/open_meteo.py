"""Adaptador da previsão horária do Open-Meteo (`/v1/forecast`)."""

import logging
import math
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from spray_planner.application.errors import WeatherUnavailableError
from spray_planner.application.ports.weather_forecast_reader import HourlyForecast
from spray_planner.domain.value_objects.coordinates import Coordinates
from spray_planner.domain.value_objects.hourly_conditions import HourlyConditions

logger = logging.getLogger(__name__)

HOURLY_VARIABLES = (
    "temperature_2m",
    "relative_humidity_2m",
    "wet_bulb_temperature_2m",
    "wind_speed_10m",
    "wind_gusts_10m",
    "precipitation",
    "precipitation_probability",
    "is_day",
)
REQUIRED_VARIABLES = (
    "temperature_2m",
    "relative_humidity_2m",
    "wind_speed_10m",
    "wind_gusts_10m",
    "precipitation",
    "is_day",
)
MAX_FORECAST_DAYS = 16
HOURS_PER_DAY = 24


class OpenMeteoForecastReader:
    """Lê a previsão horária e alinha as grandezas à hora que elas descrevem.

    No Open-Meteo, a linha `T` traz valores instantâneos em `T` (temperatura, umidade,
    vento, dia/noite) e acumulados da hora anterior (`precipitation`, `wind_gusts_10m`,
    `precipitation_probability`). A hora `[T, T+1h)` usa, portanto, os instantâneos da
    linha `T` e os acumulados da linha `T+1`.

    O fuso vem de `timezone=auto`. As horas locais recebem o `utc_offset_seconds` da
    resposta, um deslocamento único: num horizonte que cruze uma mudança de horário de
    verão, as horas depois dela ficariam uma hora deslocadas (o Brasil não tem horário
    de verão desde 2019).
    """

    def __init__(self, client: httpx.AsyncClient, base_url: str, timeout_seconds: float) -> None:
        self._client = client
        self._url = f"{base_url.rstrip('/')}/v1/forecast"
        self._timeout = timeout_seconds

    async def read_hourly(
        self, location: Coordinates, starts_at: datetime, hours: int
    ) -> HourlyForecast:
        """Até `hours` horas a partir de `starts_at`; falha vira `WeatherUnavailableError`."""
        payload = await self._fetch(location, _forecast_days(hours))
        try:
            return _parse(payload, starts_at, hours)
        except (KeyError, TypeError, ValueError) as error:
            logger.warning("weather.invalid_response", extra={"error": repr(error)})
            message = "weather provider returned an invalid response"
            raise WeatherUnavailableError(message) from error

    async def _fetch(self, location: Coordinates, forecast_days: int) -> Mapping[str, Any]:
        params: dict[str, str | int | float] = {
            "latitude": location.latitude,
            "longitude": location.longitude,
            "hourly": ",".join(HOURLY_VARIABLES),
            "timezone": "auto",
            "forecast_days": forecast_days,
            "wind_speed_unit": "kmh",
            "precipitation_unit": "mm",
        }
        try:
            response = await self._client.get(self._url, params=params, timeout=self._timeout)
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as error:
            logger.warning("weather.unavailable", extra={"error": repr(error)})
            raise WeatherUnavailableError("weather provider is unavailable") from error
        if not isinstance(payload, Mapping):
            raise WeatherUnavailableError("weather provider returned an invalid response")
        return payload


def _forecast_days(hours: int) -> int:
    """Dias a pedir: os dias locais começam à meia-noite, por isso sobra um dia; mais
    uma hora para os acumulados da última hora."""
    return min(MAX_FORECAST_DAYS, math.ceil((hours + 1) / HOURS_PER_DAY) + 1)


def _parse(payload: Mapping[str, Any], starts_at: datetime, hours: int) -> HourlyForecast:
    offset = timezone(timedelta(seconds=int(payload["utc_offset_seconds"])))
    hourly: Mapping[str, Sequence[Any]] = payload["hourly"]
    times = [datetime.fromisoformat(value).replace(tzinfo=offset) for value in hourly["time"]]

    result: list[HourlyConditions] = []
    for row in range(len(times) - 1):
        if times[row] < starts_at:
            continue
        if len(result) == hours:
            break
        conditions = _conditions(hourly, times[row], row)
        if conditions is None:
            # Valor obrigatório ausente: a série termina aqui, sem inventar o resto.
            break
        result.append(conditions)
    return HourlyForecast(timezone=str(payload["timezone"]), hours=tuple(result))


def _conditions(
    hourly: Mapping[str, Sequence[Any]], starts_at: datetime, row: int
) -> HourlyConditions | None:
    instant, accumulated = row, row + 1
    required = {
        name: hourly[name][accumulated if name in ("precipitation", "wind_gusts_10m") else instant]
        for name in REQUIRED_VARIABLES
    }
    if any(value is None for value in required.values()):
        return None
    wet_bulb = hourly["wet_bulb_temperature_2m"][instant]
    probability = hourly["precipitation_probability"][accumulated]
    return HourlyConditions(
        starts_at=starts_at,
        temperature_c=float(required["temperature_2m"]),
        relative_humidity_pct=float(required["relative_humidity_2m"]),
        wet_bulb_c=None if wet_bulb is None else float(wet_bulb),
        wind_speed_kmh=float(required["wind_speed_10m"]),
        wind_gust_kmh=float(required["wind_gusts_10m"]),
        precipitation_mm=float(required["precipitation"]),
        precipitation_probability_pct=None if probability is None else float(probability),
        is_day=bool(required["is_day"]),
    )
