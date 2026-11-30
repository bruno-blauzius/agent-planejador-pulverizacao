"""Métodos de aplicação e o veredito do terreno por método (mesmos códigos da API)."""

from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum

from spray_planner.domain.value_objects.suitability import SuitabilityLevel


class SprayMethod(StrEnum):
    """Método de aplicação (`SprayMethod` do `openapi.yaml`)."""

    KNAPSACK = "knapsack"
    TRACTOR_BOOM = "tractor_boom"
    SELF_PROPELLED = "self_propelled"
    AIRBLAST = "airblast"
    AIRCRAFT = "aircraft"
    DRONE = "drone"


# Do menos ao mais sensível a vento e Delta T (docs/dominio/condicoes-pulverizacao.md,
# seção 6.7). Desempata métodos igualmente aptos: o menos sensível arrisca menos.
WEATHER_SENSITIVITY: tuple[SprayMethod, ...] = (
    SprayMethod.KNAPSACK,
    SprayMethod.TRACTOR_BOOM,
    SprayMethod.SELF_PROPELLED,
    SprayMethod.AIRBLAST,
    SprayMethod.DRONE,
    SprayMethod.AIRCRAFT,
)


class EligibilityVerdict(StrEnum):
    """Veredito do terreno (relevo e solo) por método e dia, calculado pela API (ADR 0022)."""

    APT = "apt"
    ATTENTION = "attention"
    UNFIT = "unfit"

    @property
    def level(self) -> SuitabilityLevel:
        """O mesmo veredito na escala de aptidão do planejador."""
        return {
            EligibilityVerdict.APT: SuitabilityLevel.SUITABLE,
            EligibilityVerdict.ATTENTION: SuitabilityLevel.MARGINAL,
            EligibilityVerdict.UNFIT: SuitabilityLevel.UNSUITABLE,
        }[self]


@dataclass(frozen=True)
class MethodEligibility:
    """Veredito de um método num dia, com os motivos em código (`EligibilityReason` da API)."""

    method: SprayMethod
    verdict: EligibilityVerdict
    reasons: tuple[str, ...] = field(default=())
    area_above_limit_pct: float | None = None

    def __post_init__(self) -> None:
        if self.verdict is not EligibilityVerdict.APT and not self.reasons:
            raise ValueError("a non-apt verdict needs at least one reason")


@dataclass(frozen=True)
class GroundDay:
    """Estado do solo e veredito de cada método num dia."""

    day: date
    soil_state: str
    methods: tuple[MethodEligibility, ...]

    def eligibility(self, method: SprayMethod) -> MethodEligibility | None:
        """Veredito do método neste dia, se a fonte o avaliou."""
        return next((item for item in self.methods if item.method is method), None)
