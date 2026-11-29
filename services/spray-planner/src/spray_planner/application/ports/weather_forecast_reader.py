"""Porta de leitura da previsão do tempo horária."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from spray_planner.domain.value_objects.coordinates import Coordinates
from spray_planner.domain.value_objects.hourly_conditions import HourlyConditions


@dataclass(frozen=True)
class HourlyForecast:
    """Horas seguidas a partir da hora pedida, no fuso do local (`timezone`, IANA)."""

    timezone: str
    hours: tuple[HourlyConditions, ...]


class WeatherForecastReader(Protocol):
    """Lê a previsão horária de um ponto.

    Devolve até `hours` horas a partir de `starts_at` (início de hora, com fuso); pode
    devolver menos se o provedor não cobrir o horizonte. Lança
    `WeatherUnavailableError` quando o provedor falha ou responde algo inutilizável.
    """

    async def read_hourly(
        self, location: Coordinates, starts_at: datetime, hours: int
    ) -> HourlyForecast: ...
