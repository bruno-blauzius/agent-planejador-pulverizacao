"""Regra de Delta T: evaporação da gota e deriva (faixas do GRDC)."""

from dataclasses import dataclass

from spray_planner.domain.value_objects.hourly_conditions import HourlyConditions
from spray_planner.domain.value_objects.suitability import (
    Mitigation,
    Reason,
    ReasonCode,
    Suitability,
    SuitabilityLevel,
)

CELSIUS = "°C"


@dataclass(frozen=True)
class DeltaTRule:
    """Classifica o Delta T da hora.

    Faixas, com os limites inclusivos do lado apto:
    abaixo de `ideal_min` inapto; de `ideal_min` a `ideal_max` apto; até `marginal_max`
    marginal (gota maior e mais calda); até `restricted_max` marginal restrito (só gota
    muito grossa); acima disso inapto.
    """

    ideal_min: float
    ideal_max: float
    marginal_max: float
    restricted_max: float

    def __post_init__(self) -> None:
        bounds = (self.ideal_min, self.ideal_max, self.marginal_max, self.restricted_max)
        if self.ideal_min < 0 or list(bounds) != sorted(bounds):
            raise ValueError(f"delta T limits must be non-negative and ascending: {bounds}")

    def evaluate(self, hour: HourlyConditions) -> Suitability:
        """Aptidão pela faixa em que o Delta T da hora cai."""
        value = hour.delta_t.celsius
        if value < self.ideal_min:
            return self._lowered(
                hour, ReasonCode.DELTA_T_TOO_LOW, SuitabilityLevel.UNSUITABLE, self.ideal_min
            )
        if value <= self.ideal_max:
            return Suitability.suitable()
        if value <= self.marginal_max:
            return self._lowered(
                hour,
                ReasonCode.DELTA_T_MARGINAL,
                SuitabilityLevel.MARGINAL,
                self.ideal_max,
                (Mitigation.COARSER_DROPLETS, Mitigation.HIGHER_SPRAY_VOLUME),
            )
        if value <= self.restricted_max:
            return self._lowered(
                hour,
                ReasonCode.DELTA_T_RESTRICTED,
                SuitabilityLevel.MARGINAL,
                self.marginal_max,
                (Mitigation.VERY_COARSE_DROPLETS, Mitigation.HIGHER_SPRAY_VOLUME),
            )
        return self._lowered(
            hour, ReasonCode.DELTA_T_TOO_HIGH, SuitabilityLevel.UNSUITABLE, self.restricted_max
        )

    @staticmethod
    def _lowered(
        hour: HourlyConditions,
        code: ReasonCode,
        level: SuitabilityLevel,
        limit: float,
        mitigations: tuple[Mitigation, ...] = (),
    ) -> Suitability:
        reason = Reason(code, level, round(hour.delta_t.celsius, 1), limit, CELSIUS, hour.starts_at)
        return Suitability.lowered(reason, mitigations)
