"""Fake da porta GroundConditionsReader."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date

from spray_planner.domain.value_objects.spray_method import GroundDay, MethodEligibility


@dataclass
class FixedGround:
    """O mesmo veredito por método em todos os dias pedidos; registra os dias pedidos."""

    verdicts: Mapping[str, tuple[MethodEligibility, ...]]
    requested_days: list[tuple[date, ...]] = field(default_factory=list)

    async def ground_conditions(self, field_id: str, days: Sequence[date]) -> tuple[GroundDay, ...]:
        self.requested_days.append(tuple(days))
        methods = self.verdicts.get(field_id)
        if methods is None:
            return ()
        return tuple(GroundDay(day, "ideal", methods) for day in days)
