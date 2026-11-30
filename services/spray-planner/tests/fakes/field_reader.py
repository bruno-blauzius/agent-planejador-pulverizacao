"""Fake das portas FieldReader e ApplicationHistoryReader."""

from collections.abc import Sequence
from dataclasses import dataclass, field

from spray_planner.domain.entities.field import ApplicationRecord, Field


@dataclass
class InMemoryFields:
    """Talhões e aplicações fixos, para os testes da aplicação."""

    fields: Sequence[Field]
    applications: Sequence[ApplicationRecord] = field(default_factory=tuple)

    async def list_fields(self, farm_id: str | None = None) -> tuple[Field, ...]:
        return tuple(f for f in self.fields if farm_id is None or f.farm_id == farm_id)

    async def get_fields(self, field_ids: Sequence[str]) -> tuple[Field, ...]:
        return tuple(f for f in self.fields if f.id in field_ids)

    async def last_application(self, field_id: str) -> ApplicationRecord | None:
        records = [r for r in self.applications if r.field_id == field_id]
        return max(records, key=lambda r: r.applied_at, default=None)
