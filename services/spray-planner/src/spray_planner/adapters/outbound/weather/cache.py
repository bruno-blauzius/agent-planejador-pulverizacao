"""Cache da previsão por pedido, para vários métodos não buscarem a mesma previsão.

A indicação de método avalia seis métodos sobre a mesma previsão; sem o cache, seriam
seis chamadas iguais ao provedor. Vive o tempo de um agente (um pedido na API, uma
conversa na CLI). Falhas não são guardadas: a próxima chamada tenta de novo.
"""

from datetime import datetime

from spray_planner.application.ports.weather_forecast_reader import (
    HourlyForecast,
    WeatherForecastReader,
)
from spray_planner.domain.value_objects.coordinates import Coordinates


class CachedForecastReader:
    """Decora um `WeatherForecastReader` guardando a resposta por (local, início, horas)."""

    def __init__(self, inner: WeatherForecastReader) -> None:
        self._inner = inner
        self._cache: dict[tuple[Coordinates, datetime, int], HourlyForecast] = {}

    async def read_hourly(
        self, location: Coordinates, starts_at: datetime, hours: int
    ) -> HourlyForecast:
        key = (location, starts_at, hours)
        if key not in self._cache:
            self._cache[key] = await self._inner.read_hourly(location, starts_at, hours)
        return self._cache[key]
