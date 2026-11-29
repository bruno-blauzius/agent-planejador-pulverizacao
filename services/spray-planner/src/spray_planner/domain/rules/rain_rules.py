"""Regras de chuva: folha molhada durante a aplicação e lavagem depois dela."""

from collections.abc import Sequence
from dataclasses import dataclass

from spray_planner.domain.value_objects.hourly_conditions import HourlyConditions
from spray_planner.domain.value_objects.suitability import (
    Reason,
    ReasonCode,
    Suitability,
    SuitabilityLevel,
)

MILLIMETERS = "mm"
PERCENT = "%"


@dataclass(frozen=True)
class RainLimits:
    """Quando a chuva prevista pesa.

    Volume a partir de `block_mm` bloqueia. Sem volume suficiente, a probabilidade
    decide: a partir de `block_probability_pct` bloqueia, a partir de
    `attention_probability_pct` rebaixa para marginal (pancadas de verão são mal
    previstas em local e horário, por isso a probabilidade não é ignorada).
    """

    block_mm: float
    block_probability_pct: float
    attention_probability_pct: float

    def __post_init__(self) -> None:
        if self.block_mm <= 0:
            raise ValueError(f"rain block volume must be positive: {self.block_mm}")
        if not 0 < self.attention_probability_pct <= self.block_probability_pct <= 100:
            raise ValueError(
                "rain probabilities must satisfy 0 < attention <= block <= 100: "
                f"{self.attention_probability_pct}, {self.block_probability_pct}"
            )

    def classify(
        self,
        hours: Sequence[HourlyConditions],
        volume_code: ReasonCode,
        probability_code: ReasonCode,
    ) -> Suitability:
        """Aptidão pela chuva somada e pela maior probabilidade em `hours`."""
        if not hours:
            return Suitability.suitable()
        total_mm = round(sum(hour.precipitation_mm for hour in hours), 1)
        if total_mm >= self.block_mm:
            first_rain = next(hour for hour in hours if hour.precipitation_mm > 0)
            reason = Reason(
                volume_code,
                SuitabilityLevel.UNSUITABLE,
                total_mm,
                self.block_mm,
                MILLIMETERS,
                first_rain.starts_at,
            )
            return Suitability.lowered(reason)

        with_probability = [h for h in hours if h.precipitation_probability_pct is not None]
        if not with_probability:
            return Suitability.suitable()
        likeliest = max(with_probability, key=lambda h: h.precipitation_probability_pct or 0.0)
        probability = likeliest.precipitation_probability_pct or 0.0
        if probability >= self.block_probability_pct:
            level, limit = SuitabilityLevel.UNSUITABLE, self.block_probability_pct
        elif probability >= self.attention_probability_pct:
            level, limit = SuitabilityLevel.MARGINAL, self.attention_probability_pct
        else:
            return Suitability.suitable()
        reason = Reason(probability_code, level, probability, limit, PERCENT, likeliest.starts_at)
        return Suitability.lowered(reason)


@dataclass(frozen=True)
class RainDuringRule:
    """Chuva na própria hora: folha molhada, diluição e escorrimento."""

    limits: RainLimits

    def evaluate(self, hour: HourlyConditions) -> Suitability:
        """Aptidão pela chuva prevista na hora."""
        return self.limits.classify(
            (hour,), ReasonCode.RAIN_DURING, ReasonCode.RAIN_PROBABLE_DURING
        )


@dataclass(frozen=True)
class RainAfterRule:
    """Chuva no período sem chuva exigido depois de aplicar (lavagem do produto).

    Avalia a hora como se a aplicação terminasse no fim dela: olha as
    `rain_free_hours` horas seguintes. O período é atributo do produto; quando ele
    não informa, vale o padrão da configuração.
    """

    limits: RainLimits
    rain_free_hours: int

    def __post_init__(self) -> None:
        if self.rain_free_hours < 0:
            raise ValueError(f"rain-free hours cannot be negative: {self.rain_free_hours}")

    def evaluate(self, index: int, series: Sequence[HourlyConditions]) -> Suitability:
        """Aptidão da hora `index` de `series` pela chuva nas horas seguintes.

        `series` deve ter as horas seguintes à avaliada; se a previsão acabar antes do
        período sem chuva, o que falta não é tratado como seco: a hora vira marginal.
        """
        following = series[index + 1 : index + 1 + self.rain_free_hours]
        result = self.limits.classify(
            following, ReasonCode.RAIN_AFTER, ReasonCode.RAIN_PROBABLE_AFTER
        )
        missing_hours = self.rain_free_hours - len(following)
        if missing_hours <= 0 or result.level is SuitabilityLevel.UNSUITABLE:
            return result
        unknown = Reason(
            ReasonCode.RAIN_AFTER_UNKNOWN,
            SuitabilityLevel.MARGINAL,
            float(len(following)),
            float(self.rain_free_hours),
            "h",
            series[index].starts_at,
        )
        return Suitability.combine((result, Suitability.lowered(unknown)))
