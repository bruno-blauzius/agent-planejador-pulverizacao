"""Regras de vento médio e de rajada: deriva."""

from dataclasses import dataclass

from spray_planner.domain.value_objects.hourly_conditions import HourlyConditions
from spray_planner.domain.value_objects.suitability import (
    Mitigation,
    Reason,
    ReasonCode,
    Suitability,
    SuitabilityLevel,
)

KMH = "km/h"


@dataclass(frozen=True)
class WindRule:
    """Vento médio a 10 m entre `min_kmh` e `max_kmh` (inclusivos).

    Acima do máximo, a gota é levada: inapto. Abaixo do mínimo, o ar parado sugere
    estabilidade e gotas finas ficam suspensas: marginal, a confirmar no local.
    """

    min_kmh: float
    max_kmh: float

    def __post_init__(self) -> None:
        if not 0 <= self.min_kmh < self.max_kmh:
            raise ValueError(f"invalid wind limits: {self.min_kmh}..{self.max_kmh}")

    def evaluate(self, hour: HourlyConditions) -> Suitability:
        """Compara o vento médio da hora com a faixa."""
        speed = hour.wind_speed_kmh
        if speed > self.max_kmh:
            reason = Reason(
                ReasonCode.WIND_TOO_HIGH,
                SuitabilityLevel.UNSUITABLE,
                speed,
                self.max_kmh,
                KMH,
                hour.starts_at,
            )
            return Suitability.lowered(reason)
        if speed < self.min_kmh:
            reason = Reason(
                ReasonCode.WIND_TOO_LOW,
                SuitabilityLevel.MARGINAL,
                speed,
                self.min_kmh,
                KMH,
                hour.starts_at,
            )
            return Suitability.lowered(
                reason, (Mitigation.CONFIRM_WIND_ON_SITE, Mitigation.COARSER_DROPLETS)
            )
        return Suitability.suitable()


@dataclass(frozen=True)
class GustRule:
    """Rajada máxima da hora até `max_kmh` (inclusivo); acima, inapto.

    A média esconde picos: vento médio dentro da faixa com rajada alta ainda deriva.
    """

    max_kmh: float

    def __post_init__(self) -> None:
        if self.max_kmh <= 0:
            raise ValueError(f"invalid gust limit: {self.max_kmh}")

    def evaluate(self, hour: HourlyConditions) -> Suitability:
        """Compara a rajada da hora com o limite."""
        if hour.wind_gust_kmh <= self.max_kmh:
            return Suitability.suitable()
        reason = Reason(
            ReasonCode.GUST_TOO_HIGH,
            SuitabilityLevel.UNSUITABLE,
            hour.wind_gust_kmh,
            self.max_kmh,
            KMH,
            hour.starts_at,
        )
        return Suitability.lowered(reason)
