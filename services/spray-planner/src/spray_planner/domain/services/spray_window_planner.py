"""Do horário à janela: avalia cada hora e agrupa em janelas e períodos descartados."""

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from spray_planner.domain.rules.hourly_rule import HourlyRule
from spray_planner.domain.rules.rain_rules import RainAfterRule
from spray_planner.domain.value_objects.hourly_conditions import HourlyConditions
from spray_planner.domain.value_objects.spray_window import DiscardedPeriod, SprayWindow
from spray_planner.domain.value_objects.suitability import (
    Reason,
    ReasonCode,
    Suitability,
    SuitabilityLevel,
)


@dataclass(frozen=True)
class SprayPlan:
    """Janelas ordenadas (aptas antes de marginais, depois as mais próximas) e
    períodos descartados em ordem cronológica."""

    windows: tuple[SprayWindow, ...]
    discarded: tuple[DiscardedPeriod, ...]


@dataclass(frozen=True)
class _EvaluatedHour:
    hour: HourlyConditions
    suitability: Suitability


class SprayWindowPlanner:
    """Avalia as horas pelas regras e agrupa as consecutivas de mesmo nível.

    As horas avaliadas são as `evaluated_hours` primeiras da série; as demais servem
    só para olhar a chuva depois da aplicação.
    """

    def __init__(self, hourly_rule: HourlyRule, rain_after_rule: RainAfterRule) -> None:
        self._hourly_rule = hourly_rule
        self._rain_after_rule = rain_after_rule

    def plan(self, series: Sequence[HourlyConditions], evaluated_hours: int) -> SprayPlan:
        """Agrupa as horas avaliadas em janelas e períodos descartados."""
        if evaluated_hours < 0:
            raise ValueError(f"evaluated hours cannot be negative: {evaluated_hours}")
        evaluated = [
            _EvaluatedHour(hour, self._evaluate(index, series))
            for index, hour in enumerate(series[:evaluated_hours])
        ]
        windows: list[SprayWindow] = []
        discarded: list[DiscardedPeriod] = []
        for block in _consecutive_blocks(evaluated):
            if block[0].suitability.level is SuitabilityLevel.UNSUITABLE:
                discarded.append(_discarded_period(block))
            else:
                windows.append(_spray_window(block))
        windows.sort(key=lambda window: (window.level, window.starts_at))
        return SprayPlan(tuple(windows), tuple(discarded))

    def _evaluate(self, index: int, series: Sequence[HourlyConditions]) -> Suitability:
        return Suitability.combine(
            (
                self._hourly_rule.evaluate(series[index]),
                self._rain_after_rule.evaluate(index, series),
            )
        )


def _consecutive_blocks(hours: Sequence[_EvaluatedHour]) -> list[list[_EvaluatedHour]]:
    """Horas seguidas, sem buraco na série, com o mesmo nível e no mesmo dia.

    O bloco quebra na virada do dia (no fuso das horas, o do local): dias seguidos de
    tempo ruim viram um período descartado por dia, cada um com o seu motivo dominante,
    para o agente explicar cada dia sem a série horária.
    """
    blocks: list[list[_EvaluatedHour]] = []
    for item in hours:
        previous = blocks[-1][-1] if blocks else None
        continues = (
            previous is not None
            and previous.hour.ends_at == item.hour.starts_at
            and previous.hour.starts_at.date() == item.hour.starts_at.date()
            and previous.suitability.level is item.suitability.level
        )
        if continues:
            blocks[-1].append(item)
        else:
            blocks.append([item])
    return blocks


def _spray_window(block: Sequence[_EvaluatedHour]) -> SprayWindow:
    reasons = [reason for item in block for reason in item.suitability.reasons]
    mitigations = dict.fromkeys(
        mitigation for item in block for mitigation in item.suitability.mitigations
    )
    return SprayWindow(
        starts_at=block[0].hour.starts_at,
        ends_at=block[-1].hour.ends_at,
        level=block[0].suitability.level,
        reasons=_strongest_per_code(reasons),
        mitigations=tuple(mitigations),
    )


def _discarded_period(block: Sequence[_EvaluatedHour]) -> DiscardedPeriod:
    blocking = [
        reason
        for item in block
        for reason in item.suitability.reasons
        if reason.level is SuitabilityLevel.UNSUITABLE
    ]
    # Desempate pela ordem de aparição: Counter.most_common preserva a inserção.
    dominant_code = Counter(reason.code for reason in blocking).most_common(1)[0][0]
    dominant = _strongest(reason for reason in blocking if reason.code is dominant_code)
    all_codes = dict.fromkeys(reason.code for item in block for reason in item.suitability.reasons)
    return DiscardedPeriod(
        starts_at=block[0].hour.starts_at,
        ends_at=block[-1].hour.ends_at,
        dominant_reason=dominant,
        other_codes=tuple(code for code in all_codes if code is not dominant_code),
    )


def _strongest_per_code(reasons: Iterable[Reason]) -> tuple[Reason, ...]:
    by_code: dict[ReasonCode, list[Reason]] = {}
    for reason in reasons:
        by_code.setdefault(reason.code, []).append(reason)
    return tuple(_strongest(group) for group in by_code.values())


def _strongest(reasons: Iterable[Reason]) -> Reason:
    """O motivo mais distante do próprio limite; no empate, o primeiro."""
    return max(reasons, key=lambda reason: abs(reason.measured - reason.limit))
