"""Condições meteorológicas de uma hora de previsão."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from spray_planner.domain.value_objects.delta_t import DeltaT

ONE_HOUR = timedelta(hours=1)


@dataclass(frozen=True)
class HourlyConditions:
    """Uma hora inteira, de `starts_at` a `starts_at + 1h`.

    Grandezas instantâneas (temperatura, umidade, vento) valem para o início da hora;
    grandezas acumuladas (chuva, rajada máxima) valem para a hora toda. Quem lê a
    previsão é responsável por alinhar as duas (no Open-Meteo, a chuva e a rajada de
    uma linha se referem à hora anterior a ela).
    """

    starts_at: datetime
    temperature_c: float
    relative_humidity_pct: float
    wind_speed_kmh: float
    wind_gust_kmh: float
    precipitation_mm: float
    is_day: bool
    wet_bulb_c: float | None = None
    precipitation_probability_pct: float | None = None

    def __post_init__(self) -> None:
        if self.starts_at.tzinfo is None:
            raise ValueError("starts_at must be timezone-aware")
        if not 0 <= self.relative_humidity_pct <= 100:
            raise ValueError(f"relative humidity out of range: {self.relative_humidity_pct}")
        if self.wind_speed_kmh < 0 or self.wind_gust_kmh < 0:
            raise ValueError("wind speed cannot be negative")
        if self.precipitation_mm < 0:
            raise ValueError("precipitation cannot be negative")
        probability = self.precipitation_probability_pct
        if probability is not None and not 0 <= probability <= 100:
            raise ValueError(f"precipitation probability out of range: {probability}")

    @property
    def ends_at(self) -> datetime:
        """Fim (exclusivo) da hora."""
        return self.starts_at + ONE_HOUR

    @property
    def delta_t(self) -> DeltaT:
        """Delta T pelo bulbo úmido do provedor, ou pela fórmula de Stull se ele faltar."""
        if self.wet_bulb_c is not None:
            return DeltaT.from_wet_bulb(self.temperature_c, self.wet_bulb_c)
        return DeltaT.from_temperature_and_humidity(self.temperature_c, self.relative_humidity_pct)
