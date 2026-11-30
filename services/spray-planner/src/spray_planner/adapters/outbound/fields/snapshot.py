"""Talhões de um pedido, enviados pela API junto com a mensagem do usuário (ADR 0026).

A API já aplicou empresa e escopo de fazendas: o retrato contém só o que o usuário pode
ver, e vale só para aquele pedido. A trafegabilidade chega por dia, como a API a calcula
(`TrafficabilityDay`); dia ausente fica sem veredito, e o caso de uso o trata como atenção.
"""

from collections.abc import Iterable, Mapping, Sequence
from datetime import date

from spray_planner.domain.entities.field import ApplicationRecord, Field
from spray_planner.domain.value_objects.spray_method import GroundDay


class RequestFieldSnapshot:
    """Implementa `FieldReader`, `ApplicationHistoryReader` e `GroundConditionsReader`."""

    def __init__(
        self,
        fields: Iterable[Field],
        last_applications: Mapping[str, ApplicationRecord] | None = None,
        ground: Mapping[str, Iterable[GroundDay]] | None = None,
    ) -> None:
        self._fields = {field.id: field for field in fields}
        self._last_applications = dict(last_applications or {})
        self._ground = {
            field_id: {day.day: day for day in days} for field_id, days in (ground or {}).items()
        }

    @property
    def fields(self) -> tuple[Field, ...]:
        """Os talhões do retrato, na ordem recebida."""
        return tuple(self._fields.values())

    async def list_fields(self, farm_id: str | None = None) -> tuple[Field, ...]:
        return tuple(f for f in self._fields.values() if farm_id is None or f.farm_id == farm_id)

    async def get_fields(self, field_ids: Sequence[str]) -> tuple[Field, ...]:
        return tuple(self._fields[i] for i in field_ids if i in self._fields)

    async def last_application(self, field_id: str) -> ApplicationRecord | None:
        return self._last_applications.get(field_id)

    async def ground_conditions(self, field_id: str, days: Sequence[date]) -> tuple[GroundDay, ...]:
        by_day = self._ground.get(field_id, {})
        return tuple(by_day[day] for day in days if day in by_day)
