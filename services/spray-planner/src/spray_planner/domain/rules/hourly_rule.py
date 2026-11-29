"""Contrato das regras de aptidão avaliadas hora a hora (padrão Specification)."""

from collections.abc import Sequence
from typing import Protocol

from spray_planner.domain.value_objects.hourly_conditions import HourlyConditions
from spray_planner.domain.value_objects.suitability import Suitability


class HourlyRule(Protocol):
    """Avalia uma hora isolada e devolve a aptidão com o motivo."""

    def evaluate(self, hour: HourlyConditions) -> Suitability: ...


class AllHourlyRules:
    """Combina várias regras pela pior aptidão (todas precisam aprovar)."""

    def __init__(self, rules: Sequence[HourlyRule]) -> None:
        self._rules = tuple(rules)

    def evaluate(self, hour: HourlyConditions) -> Suitability:
        """Avalia todas as regras e junta os motivos."""
        return Suitability.combine(rule.evaluate(hour) for rule in self._rules)
