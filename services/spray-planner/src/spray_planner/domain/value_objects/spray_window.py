"""Janelas de pulverização e períodos descartados, já agrupados."""

from dataclasses import dataclass
from datetime import datetime

from spray_planner.domain.value_objects.suitability import (
    Mitigation,
    Reason,
    ReasonCode,
    SuitabilityLevel,
)


@dataclass(frozen=True)
class SprayWindow:
    """Período contínuo apto ou marginal, de `starts_at` a `ends_at` (exclusivo).

    `reasons` traz um motivo por código (o mais distante do limite), para a
    janela marginal ser explicada sem a série horária.
    """

    starts_at: datetime
    ends_at: datetime
    level: SuitabilityLevel
    reasons: tuple[Reason, ...]
    mitigations: tuple[Mitigation, ...]

    def __post_init__(self) -> None:
        if self.ends_at <= self.starts_at:
            raise ValueError("window must end after it starts")
        if self.level is SuitabilityLevel.UNSUITABLE:
            raise ValueError("an unsuitable period is not a spray window")

    @property
    def duration_minutes(self) -> int:
        """Duração inteira em minutos."""
        return int((self.ends_at - self.starts_at).total_seconds() // 60)


@dataclass(frozen=True)
class DiscardedPeriod:
    """Período contínuo inapto, com o motivo dominante e os demais códigos.

    `dominant_reason` é o motivo inapto mais frequente no período, representado pela
    hora mais distante do limite (ex.: a rajada de 47 km/h das 14h).
    """

    starts_at: datetime
    ends_at: datetime
    dominant_reason: Reason
    other_codes: tuple[ReasonCode, ...]

    def __post_init__(self) -> None:
        if self.ends_at <= self.starts_at:
            raise ValueError("period must end after it starts")
