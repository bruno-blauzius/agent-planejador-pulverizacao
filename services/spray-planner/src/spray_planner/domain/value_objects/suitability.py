"""Aptidão de uma hora ou janela para pulverizar, com motivos e mitigações."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum, StrEnum


class SuitabilityLevel(IntEnum):
    """Níveis ordenados do melhor para o pior; combinar fica com o maior."""

    SUITABLE = 0
    MARGINAL = 1
    UNSUITABLE = 2

    @property
    def code(self) -> str:
        """Nome estável para serializar (`suitable`, `marginal`, `unsuitable`)."""
        return self.name.lower()


class ReasonCode(StrEnum):
    """Por que uma hora não é plenamente apta. O texto ao usuário é do agente."""

    DELTA_T_TOO_LOW = "delta_t_too_low"
    DELTA_T_MARGINAL = "delta_t_marginal"
    DELTA_T_RESTRICTED = "delta_t_restricted"
    DELTA_T_TOO_HIGH = "delta_t_too_high"
    WIND_TOO_LOW = "wind_too_low"
    WIND_TOO_HIGH = "wind_too_high"
    GUST_TOO_HIGH = "gust_too_high"
    RAIN_DURING = "rain_during"
    RAIN_PROBABLE_DURING = "rain_probable_during"
    RAIN_AFTER = "rain_after"
    RAIN_PROBABLE_AFTER = "rain_probable_after"
    RAIN_AFTER_UNKNOWN = "rain_after_unknown"
    NIGHT = "night"


class Mitigation(StrEnum):
    """O que pode tornar aceitável uma hora marginal, se a bula permitir."""

    COARSER_DROPLETS = "coarser_droplets"
    VERY_COARSE_DROPLETS = "very_coarse_droplets"
    HIGHER_SPRAY_VOLUME = "higher_spray_volume"
    CONFIRM_WIND_ON_SITE = "confirm_wind_on_site"


@dataclass(frozen=True)
class Reason:
    """Motivo com o valor que o indicou, para o agente explicar sem refazer contas.

    `measured` e `limit` usam a mesma unidade (`unit`); `at` é o início da hora.
    """

    code: ReasonCode
    level: SuitabilityLevel
    measured: float
    limit: float
    unit: str
    at: datetime

    def __post_init__(self) -> None:
        if self.level is SuitabilityLevel.SUITABLE:
            raise ValueError("a reason must lower suitability")


@dataclass(frozen=True)
class Suitability:
    """Resultado de uma ou mais regras para a mesma hora."""

    level: SuitabilityLevel
    reasons: tuple[Reason, ...] = field(default=())
    mitigations: tuple[Mitigation, ...] = field(default=())

    def __post_init__(self) -> None:
        if self.level is not SuitabilityLevel.SUITABLE and not self.reasons:
            raise ValueError("a non-suitable result needs at least one reason")

    @classmethod
    def suitable(cls) -> "Suitability":
        """Nenhuma restrição."""
        return cls(SuitabilityLevel.SUITABLE)

    @classmethod
    def lowered(cls, reason: Reason, mitigations: Iterable[Mitigation] = ()) -> "Suitability":
        """Rebaixada por um único motivo, no nível do próprio motivo."""
        return cls(reason.level, (reason,), tuple(mitigations))

    @classmethod
    def combine(cls, results: Iterable["Suitability"]) -> "Suitability":
        """Fica com o pior nível; junta todos os motivos e mitigações, sem repetir."""
        results = tuple(results)
        if not results:
            return cls.suitable()
        level = max(result.level for result in results)
        reasons = tuple(reason for result in results for reason in result.reasons)
        mitigations = tuple(
            dict.fromkeys(mitigation for result in results for mitigation in result.mitigations)
        )
        return cls(level, reasons, mitigations)
