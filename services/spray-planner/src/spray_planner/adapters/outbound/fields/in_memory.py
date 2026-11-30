"""Catálogo de talhões e histórico de aplicações em memória.

Usado na CLI e nas avaliações até o cliente HTTP da API existir (roadmap do README:
"vários talhões, adaptador em memória"). O formato do `seed.json` segue o `Field` do
`openapi.yaml` (cultura com `code` e `name`, área em texto decimal), mais um ponto
representativo do talhão, que a API ainda não expõe.
"""

import json
from collections.abc import Iterable, Sequence
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from spray_planner.domain.entities.field import ApplicationRecord, CropRef, Field, ProductKind
from spray_planner.domain.value_objects.coordinates import Coordinates

DEFAULT_SEED = Path(__file__).with_name("seed.json")


class InMemoryFieldCatalog:
    """Implementa `FieldReader` e `ApplicationHistoryReader` sobre dados carregados uma vez."""

    def __init__(self, fields: Iterable[Field], applications: Iterable[ApplicationRecord]) -> None:
        self._fields = {field.id: field for field in fields}
        self._applications = tuple(applications)

    @classmethod
    def from_seed(cls, path: Path = DEFAULT_SEED) -> "InMemoryFieldCatalog":
        """Carrega o arquivo de dados de exemplo; dado inválido falha na hora, com o motivo."""
        raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            fields=(_field(item) for item in raw["fields"]),
            applications=(_application(item) for item in raw["applications"]),
        )

    async def list_fields(self, farm_id: str | None = None) -> tuple[Field, ...]:
        return tuple(f for f in self._fields.values() if farm_id is None or f.farm_id == farm_id)

    async def get_fields(self, field_ids: Sequence[str]) -> tuple[Field, ...]:
        return tuple(self._fields[i] for i in field_ids if i in self._fields)

    async def last_application(self, field_id: str) -> ApplicationRecord | None:
        records = [record for record in self._applications if record.field_id == field_id]
        return max(records, key=lambda record: record.applied_at, default=None)


def _field(item: dict[str, Any]) -> Field:
    return Field(
        id=item["id"],
        farm_id=item["farm_id"],
        farm_name=item["farm_name"],
        name=item["name"],
        block=item.get("block"),
        crop=CropRef(code=item["crop"]["code"], name=item["crop"]["name"]),
        variety=item.get("variety"),
        area_ha=Decimal(item["area_ha"]),
        location=Coordinates(item["latitude"], item["longitude"]),
    )


def _application(item: dict[str, Any]) -> ApplicationRecord:
    return ApplicationRecord(
        field_id=item["field_id"],
        applied_at=datetime.fromisoformat(item["applied_at"]),
        product_name=item["product_name"],
        product_kind=ProductKind(item["product_kind"]),
    )
