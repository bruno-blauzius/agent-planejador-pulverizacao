"""Previsões sintéticas e reprodutíveis, para avaliações e para a CLI sem depender do tempo real.

Cada cenário parte de um dia típico de primavera no Sul do Brasil (madrugada úmida e
calma, tarde mais seca e ventilada) e altera horas específicas para provocar um
comportamento do agente (docs/dominio/condicoes-pulverizacao.md, seção 12.2). A
umidade e a temperatura geram o Delta T pela fórmula de Stull, como numa estação
sem bulbo úmido.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone

from spray_planner.application.errors import WeatherUnavailableError
from spray_planner.application.ports.weather_forecast_reader import HourlyForecast
from spray_planner.domain.value_objects.coordinates import Coordinates
from spray_planner.domain.value_objects.hourly_conditions import HourlyConditions

SCENARIO_TIMEZONE = "America/Sao_Paulo"
SCENARIO_OFFSET = timezone(timedelta(hours=-3))
# "Agora" dos cenários: 05h do dia 0. Os casos de avaliação falam em "hoje" e "amanhã"
# a partir daqui.
SCENARIO_NOW = datetime(2026, 12, 1, 5, 0, tzinfo=SCENARIO_OFFSET)
SUNRISE_HOUR, SUNSET_HOUR = 6, 19

# Perfil por hora local (0 a 23): temperatura (°C), umidade relativa (%) e vento (km/h).
BASE_TEMPERATURE = (
    16.0, 15.5, 15.0, 15.0, 14.5, 14.5, 15.5, 17.0, 19.0, 21.0, 22.5, 24.0,
    25.5, 26.5, 27.0, 27.0, 26.0, 24.5, 22.5, 21.0, 19.5, 18.5, 17.5, 16.5,
)  # fmt: skip
BASE_HUMIDITY = (
    94.0, 95.0, 96.0, 96.0, 97.0, 97.0, 93.0, 87.0, 80.0, 73.0, 67.0, 62.0,
    58.0, 55.0, 53.0, 53.0, 56.0, 61.0, 68.0, 75.0, 81.0, 85.0, 89.0, 92.0,
)  # fmt: skip
BASE_WIND = (
    2.0, 2.0, 1.5, 1.5, 1.5, 2.0, 2.5, 4.0, 5.5, 6.5, 7.0, 7.5,
    8.0, 8.0, 8.0, 7.5, 7.0, 6.0, 4.5, 3.5, 3.0, 2.5, 2.0, 2.0,
)  # fmt: skip
GUST_FACTOR = 1.8
BASE_RAIN_PROBABILITY = 5.0

# Altera uma hora do dia típico; recebe o dia (0 = o dia de SCENARIO_NOW) e a hora local.
HourAdjustment = Callable[[int, int, HourlyConditions], HourlyConditions]


@dataclass(frozen=True)
class Scenario:
    """Um cenário: descrição para quem lê o caso de avaliação e o ajuste das horas."""

    description: str
    adjust: HourAdjustment | None = None
    unavailable: bool = False


def _typical_hour(starts_at: datetime) -> HourlyConditions:
    hour = starts_at.hour
    return HourlyConditions(
        starts_at=starts_at,
        temperature_c=BASE_TEMPERATURE[hour],
        relative_humidity_pct=BASE_HUMIDITY[hour],
        wind_speed_kmh=BASE_WIND[hour],
        wind_gust_kmh=round(BASE_WIND[hour] * GUST_FACTOR, 1),
        precipitation_mm=0.0,
        precipitation_probability_pct=BASE_RAIN_PROBABILITY,
        is_day=SUNRISE_HOUR <= hour < SUNSET_HOUR,
    )


def _hot_dry_afternoons(day: int, hour: int, conditions: HourlyConditions) -> HourlyConditions:
    if 12 <= hour <= 16:
        return replace(conditions, temperature_c=33.5, relative_humidity_pct=28.0)
    if hour in (11, 17):
        return replace(conditions, temperature_c=31.0, relative_humidity_pct=36.0)
    return conditions


def _gusty_first_two_afternoons(
    day: int, hour: int, conditions: HourlyConditions
) -> HourlyConditions:
    if day <= 1 and 10 <= hour <= 16:
        return replace(conditions, wind_speed_kmh=9.0, wind_gust_kmh=38.0)
    return conditions


def _rain_late_afternoon_today(
    day: int, hour: int, conditions: HourlyConditions
) -> HourlyConditions:
    if day == 0 and hour in (16, 17):
        return replace(conditions, precipitation_mm=2.5, precipitation_probability_pct=85.0)
    return conditions


def _rainy_and_windy_week(day: int, hour: int, conditions: HourlyConditions) -> HourlyConditions:
    if 11 <= hour <= 18:
        return replace(conditions, precipitation_mm=1.5, precipitation_probability_pct=85.0)
    if SUNRISE_HOUR <= hour < 11:
        return replace(conditions, wind_speed_kmh=13.0, wind_gust_kmh=30.0)
    return conditions


SCENARIOS: Mapping[str, Scenario] = {
    "ideal_week": Scenario("Cinco dias típicos: janelas aptas das 09h às 19h."),
    "hot_dry_afternoon": Scenario(
        "Tardes quentes e secas: Delta T acima de 12 °C das 12h às 16h.", _hot_dry_afternoons
    ),
    "gusty_afternoon": Scenario(
        "Vento médio de 9 km/h com rajadas de 38 km/h das 10h às 16h hoje e amanhã.",
        _gusty_first_two_afternoons,
    ),
    "rain_late_afternoon": Scenario(
        "Chuva de 2,5 mm às 16h e às 17h de hoje; manhã boa.", _rain_late_afternoon_today
    ),
    "rainy_week": Scenario(
        "Semana inteira com chuva à tarde e vento forte de manhã: nenhuma janela.",
        _rainy_and_windy_week,
    ),
    "weather_down": Scenario("Provedor de clima fora do ar.", unavailable=True),
}


class ScenarioForecastReader:
    """Previsão sintética de um cenário de `SCENARIOS`, igual para qualquer coordenada."""

    def __init__(self, scenario_name: str) -> None:
        if scenario_name not in SCENARIOS:
            known = ", ".join(sorted(SCENARIOS))
            raise ValueError(f"unknown weather scenario {scenario_name!r}; known: {known}")
        self._scenario = SCENARIOS[scenario_name]

    async def read_hourly(
        self, location: Coordinates, starts_at: datetime, hours: int
    ) -> HourlyForecast:
        """Horas do cenário a partir de `starts_at`, no fuso de Brasília."""
        if self._scenario.unavailable:
            raise WeatherUnavailableError("weather scenario simulates a provider outage")
        local_start = starts_at.astimezone(SCENARIO_OFFSET)
        result = tuple(self._hour(local_start + timedelta(hours=index)) for index in range(hours))
        return HourlyForecast(SCENARIO_TIMEZONE, result)

    def _hour(self, starts_at: datetime) -> HourlyConditions:
        conditions = _typical_hour(starts_at)
        if self._scenario.adjust is None:
            return conditions
        day = (starts_at.date() - SCENARIO_NOW.date()).days
        return self._scenario.adjust(day, starts_at.hour, conditions)
