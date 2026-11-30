"""Cruza cultura, terreno e janelas de clima de cada método e ordena os métodos.

O terreno (relevo e solo) chega pronto da API, por dia; as janelas de cada método vêm
do planejador com os limites de clima daquele método. Aqui só se combina:
- janela em dia de terreno `unfit` não conta (o trator atolaria na janela ótima);
- janela em dia de terreno `attention` conta, mas o método fica, no máximo, marginal.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from spray_planner.domain.rules.crop_method_rule import CropFit
from spray_planner.domain.value_objects.spray_method import (
    WEATHER_SENSITIVITY,
    GroundDay,
    MethodEligibility,
    SprayMethod,
)
from spray_planner.domain.value_objects.spray_window import SprayWindow
from spray_planner.domain.value_objects.suitability import SuitabilityLevel


@dataclass(frozen=True)
class MethodWindow:
    """Janela de clima do método, com o veredito do terreno no dia dela."""

    window: SprayWindow
    ground: MethodEligibility | None

    @property
    def level(self) -> SuitabilityLevel:
        """O pior entre o clima da janela e o terreno do dia (sem dado de terreno: atenção)."""
        ground_level = (
            self.ground.verdict.level if self.ground is not None else SuitabilityLevel.MARGINAL
        )
        return max(self.window.level, ground_level)


@dataclass(frozen=True)
class AreaCoverage:
    """Quanto da área o método cobre nas janelas usáveis, pela capacidade operacional.

    `capacity_ha_per_hour` é de referência por método enquanto não há cadastro de
    equipamentos (seção 6.8: duração da janela × capacidade ≥ área do talhão).
    """

    area_ha: float
    capacity_ha_per_hour: float
    usable_minutes: int

    def __post_init__(self) -> None:
        if self.area_ha <= 0 or self.capacity_ha_per_hour <= 0:
            raise ValueError("area and capacity must be positive")

    @property
    def hours_needed(self) -> float:
        """Horas de aplicação para cobrir a área toda."""
        return round(self.area_ha / self.capacity_ha_per_hour, 1)

    @property
    def coverable_area_ha(self) -> float:
        """Área que cabe nas janelas usáveis (no máximo, a do talhão)."""
        return round(min(self.area_ha, self.capacity_ha_per_hour * self.usable_minutes / 60), 1)

    @property
    def covers_area(self) -> bool:
        """As janelas usáveis comportam a área inteira."""
        return self.capacity_ha_per_hour * self.usable_minutes / 60 >= self.area_ha


@dataclass(frozen=True)
class MethodAssessment:
    """Um método avaliado: nível geral, janelas usáveis, cobertura da área e quantas
    janelas o terreno tirou."""

    method: SprayMethod
    level: SuitabilityLevel
    crop_fit: CropFit
    windows: tuple[MethodWindow, ...]
    ground_by_day: tuple[tuple[date, MethodEligibility | None], ...]
    coverage: AreaCoverage
    windows_lost_to_ground: int = 0
    suitable_minutes: int = 0


def assess_method(
    method: SprayMethod,
    crop_fit: CropFit,
    weather_windows: Sequence[SprayWindow],
    ground_days: Sequence[GroundDay],
    area_ha: float,
    capacity_ha_per_hour: float,
) -> MethodAssessment:
    """Avalia um método; cultura inapta encerra sem olhar clima nem terreno."""
    ground = {day.day: day.eligibility(method) for day in ground_days}
    ground_by_day = tuple(sorted(ground.items()))
    if crop_fit.level is SuitabilityLevel.UNSUITABLE:
        return MethodAssessment(
            method,
            SuitabilityLevel.UNSUITABLE,
            crop_fit,
            (),
            ground_by_day,
            AreaCoverage(area_ha, capacity_ha_per_hour, 0),
        )

    usable: list[MethodWindow] = []
    lost = 0
    for window in weather_windows:
        eligibility = ground.get(window.starts_at.date())
        if eligibility is not None and eligibility.verdict.level is SuitabilityLevel.UNSUITABLE:
            lost += 1
            continue
        usable.append(MethodWindow(window, eligibility))

    suitable_minutes = sum(
        item.window.duration_minutes for item in usable if item.level is SuitabilityLevel.SUITABLE
    )
    usable_minutes = sum(item.window.duration_minutes for item in usable)
    level = min((item.level for item in usable), default=SuitabilityLevel.UNSUITABLE)
    return MethodAssessment(
        method=method,
        level=max(level, crop_fit.level),
        crop_fit=crop_fit,
        windows=tuple(sorted(usable, key=lambda item: item.window.starts_at)),
        ground_by_day=ground_by_day,
        coverage=AreaCoverage(area_ha, capacity_ha_per_hour, usable_minutes),
        windows_lost_to_ground=lost,
        suitable_minutes=suitable_minutes,
    )


def rank_methods(
    assessments: Mapping[SprayMethod, MethodAssessment],
) -> tuple[MethodAssessment, ...]:
    """Do mais ao menos indicado.

    Primeiro o nível (apto, marginal, inapto); depois quem cobre a área inteira nas
    janelas; entre os que cobrem, o menos sensível ao tempo; entre os que não cobrem, o
    que cobre mais área.
    """

    def key(item: MethodAssessment) -> tuple[int, int, float, int]:
        covers = item.coverage.covers_area
        return (
            item.level,
            0 if covers else 1,
            0.0 if covers else -item.coverage.coverable_area_ha,
            WEATHER_SENSITIVITY.index(item.method),
        )

    return tuple(sorted(assessments.values(), key=key))
