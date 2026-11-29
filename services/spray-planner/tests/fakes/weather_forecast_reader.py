"""Fakes da porta WeatherForecastReader e do relógio."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from spray_planner.application.errors import WeatherUnavailableError
from spray_planner.application.ports.weather_forecast_reader import HourlyForecast
from spray_planner.domain.value_objects.coordinates import Coordinates
from spray_planner.domain.value_objects.hourly_conditions import HourlyConditions


@dataclass
class ForecastRequest:
    """Um pedido recebido pelo fake, para os testes conferirem."""

    location: Coordinates
    starts_at: datetime
    hours: int


@dataclass
class InMemoryWeatherForecastReader:
    """Devolve horas fixas (até o número pedido) e registra os pedidos."""

    hours: Sequence[HourlyConditions]
    timezone: str = "America/Sao_Paulo"
    requests: list[ForecastRequest] = field(default_factory=list)

    async def read_hourly(
        self, location: Coordinates, starts_at: datetime, hours: int
    ) -> HourlyForecast:
        self.requests.append(ForecastRequest(location, starts_at, hours))
        return HourlyForecast(self.timezone, tuple(self.hours[:hours]))


class UnavailableWeatherForecastReader:
    """Provedor de clima fora do ar."""

    async def read_hourly(
        self, location: Coordinates, starts_at: datetime, hours: int
    ) -> HourlyForecast:
        raise WeatherUnavailableError("weather provider is down")


@dataclass
class FixedClock:
    """Relógio parado em `moment`."""

    moment: datetime

    def now(self) -> datetime:
        return self.moment
