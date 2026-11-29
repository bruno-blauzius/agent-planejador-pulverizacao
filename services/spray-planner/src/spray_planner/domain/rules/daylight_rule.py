"""Regra de período do dia: noite não é sugerida por padrão."""

from dataclasses import dataclass

from spray_planner.domain.value_objects.hourly_conditions import HourlyConditions
from spray_planner.domain.value_objects.suitability import (
    Reason,
    ReasonCode,
    Suitability,
    SuitabilityLevel,
)


@dataclass(frozen=True)
class DaylightRule:
    """Hora noturna é inapta.

    A noite concentra o risco de inversão térmica, que a previsão não mede
    diretamente; até existir a regra de risco de inversão, a noite fica de fora.
    """

    def evaluate(self, hour: HourlyConditions) -> Suitability:
        """Inapta quando a hora é noturna."""
        if hour.is_day:
            return Suitability.suitable()
        reason = Reason(
            ReasonCode.NIGHT, SuitabilityLevel.UNSUITABLE, 0.0, 1.0, "is_day", hour.starts_at
        )
        return Suitability.lowered(reason)
