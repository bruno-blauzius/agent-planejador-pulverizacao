"""Caso de uso: janelas de pulverização de um ponto nos próximos dias."""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from spray_planner.application.dto.spray_windows import (
    FindSprayWindowsInput,
    FindSprayWindowsOutput,
)
from spray_planner.application.errors import PlanningRequestError, WeatherUnavailableError
from spray_planner.application.ports.clock import Clock
from spray_planner.application.ports.weather_forecast_reader import WeatherForecastReader
from spray_planner.domain.rules.hourly_rule import HourlyRule
from spray_planner.domain.rules.rain_rules import RainAfterRule, RainLimits
from spray_planner.domain.services.spray_window_planner import SprayWindowPlanner
from spray_planner.domain.value_objects.coordinates import Coordinates

logger = logging.getLogger(__name__)

HOURS_PER_DAY = 24


@dataclass(frozen=True)
class FindSprayWindowsPolicy:
    """Limites do pedido e do tamanho da resposta (configuração, não constante)."""

    max_days: int
    default_rain_free_hours: int
    max_rain_free_hours: int
    max_windows: int

    def __post_init__(self) -> None:
        if self.max_days < 1 or self.max_windows < 1:
            raise ValueError("max_days and max_windows must be at least 1")
        if not 0 <= self.default_rain_free_hours <= self.max_rain_free_hours:
            raise ValueError("default rain-free hours must be between 0 and the maximum")


class FindSprayWindows:
    """Busca a previsão, avalia cada hora pelas regras e devolve janelas agrupadas.

    A primeira hora avaliada é a próxima hora cheia. A previsão é pedida com as horas
    extras do período sem chuva, para a chuva logo depois do horizonte também contar.
    """

    def __init__(
        self,
        weather: WeatherForecastReader,
        clock: Clock,
        hourly_rule: HourlyRule,
        rain_limits: RainLimits,
        policy: FindSprayWindowsPolicy,
    ) -> None:
        self._weather = weather
        self._clock = clock
        self._hourly_rule = hourly_rule
        self._rain_limits = rain_limits
        self._policy = policy

    async def execute(self, request: FindSprayWindowsInput) -> FindSprayWindowsOutput:
        """Janelas do ponto pedido; lança `PlanningRequestError` ou `WeatherUnavailableError`."""
        location = self._location(request)
        rain_free_hours = self._rain_free_hours(request)
        self._check_days(request.days)

        starts_at = _next_full_hour(self._clock.now())
        evaluated_hours = request.days * HOURS_PER_DAY
        forecast = await self._weather.read_hourly(
            location, starts_at, evaluated_hours + rain_free_hours
        )
        if not forecast.hours:
            raise WeatherUnavailableError("weather provider returned no hours")

        planner = SprayWindowPlanner(
            self._hourly_rule, RainAfterRule(self._rain_limits, rain_free_hours)
        )
        plan = planner.plan(forecast.hours, evaluated_hours)
        evaluated = forecast.hours[:evaluated_hours]
        windows = plan.windows[: self._policy.max_windows]
        logger.info(
            "spray_windows.found",
            extra={
                "evaluated_hours": len(evaluated),
                "windows": len(plan.windows),
                "discarded": len(plan.discarded),
            },
        )
        return FindSprayWindowsOutput(
            location=location,
            timezone=forecast.timezone,
            evaluated_from=evaluated[0].starts_at,
            evaluated_until=evaluated[-1].ends_at,
            rain_free_hours=rain_free_hours,
            windows=windows,
            windows_omitted=len(plan.windows) - len(windows),
            discarded=plan.discarded,
        )

    @staticmethod
    def _location(request: FindSprayWindowsInput) -> Coordinates:
        try:
            return Coordinates(request.latitude, request.longitude)
        except ValueError as error:
            raise PlanningRequestError(str(error)) from error

    def _rain_free_hours(self, request: FindSprayWindowsInput) -> int:
        if request.rain_free_hours is None:
            return self._policy.default_rain_free_hours
        if not 0 <= request.rain_free_hours <= self._policy.max_rain_free_hours:
            raise PlanningRequestError(
                f"rain_free_hours must be between 0 and {self._policy.max_rain_free_hours}"
            )
        return request.rain_free_hours

    def _check_days(self, days: int) -> None:
        if not 1 <= days <= self._policy.max_days:
            raise PlanningRequestError(f"days must be between 1 and {self._policy.max_days}")


def _next_full_hour(moment: datetime) -> datetime:
    """A hora cheia atual se `moment` cai exatamente nela; senão, a seguinte."""
    if moment.tzinfo is None:
        raise ValueError("clock must return a timezone-aware datetime")
    truncated = moment.replace(minute=0, second=0, microsecond=0)
    return truncated if truncated == moment else truncated + timedelta(hours=1)
