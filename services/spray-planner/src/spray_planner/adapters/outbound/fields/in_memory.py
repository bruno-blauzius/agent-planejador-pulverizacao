"""Catálogo de talhões, histórico de aplicações e veredito do terreno em memória.

Usado na CLI e nas avaliações até o cliente HTTP da API existir (roadmap do README:
"vários talhões, adaptador em memória"). O formato do `seed.json` segue o `openapi.yaml`:
o talhão segue o `Field` (cultura com `code` e `name`, área em texto decimal), mais um
ponto representativo, que a API ainda não expõe; o `ground` segue um `TrafficabilityDay`
(`soil_state` e `methods` com `MethodEligibility`), gravado uma vez e repetido em todos os
dias pedidos, porque aqui não há a projeção diária que a API faz.
"""

import json
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from spray_planner.domain.entities.field import ApplicationRecord, CropRef, Field, ProductKind
from spray_planner.domain.value_objects.coordinates import Coordinates
from spray_planner.domain.value_objects.spray_method import (
    EligibilityVerdict,
    GroundDay,
    MethodEligibility,
    SprayMethod,
)

DEFAULT_SEED = Path(__file__).with_name("seed.json")


class InMemoryFieldCatalog:
    """Implementa `FieldReader`, `ApplicationHistoryReader` e `GroundConditionsReader`."""

    def __init__(
        self,
        fields: Iterable[Field],
        applications: Iterable[ApplicationRecord],
        ground: Mapping[str, tuple[str, tuple[MethodEligibility, ...]]] | None = None,
    ) -> None:
        self._fields = {field.id: field for field in fields}
        self._applications = tuple(applications)
        self._ground = dict(ground or {})

    @classmethod
    def from_seed(cls, path: Path = DEFAULT_SEED) -> "InMemoryFieldCatalog":
        """Carrega o arquivo de dados de exemplo; dado inválido falha na hora, com o motivo."""
        raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return cls(
            fields=(_field(item) for item in raw["fields"]),
            applications=(_application(item) for item in raw["applications"]),
            ground={
                item["id"]: _ground(item["ground"]) for item in raw["fields"] if "ground" in item
            },
        )

    async def list_fields(self, farm_id: str | None = None) -> tuple[Field, ...]:
        return tuple(f for f in self._fields.values() if farm_id is None or f.farm_id == farm_id)

    async def get_fields(self, field_ids: Sequence[str]) -> tuple[Field, ...]:
        return tuple(self._fields[i] for i in field_ids if i in self._fields)

    async def last_application(self, field_id: str) -> ApplicationRecord | None:
        records = [record for record in self._applications if record.field_id == field_id]
        return max(records, key=lambda record: record.applied_at, default=None)

    async def ground_conditions(self, field_id: str, days: Sequence[date]) -> tuple[GroundDay, ...]:
        if field_id not in self._ground:
            return ()
        soil_state, methods = self._ground[field_id]
        return tuple(GroundDay(day, soil_state, methods) for day in days)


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


def _ground(item: dict[str, Any]) -> tuple[str, tuple[MethodEligibility, ...]]:
    methods = tuple(
        MethodEligibility(
            method=SprayMethod(entry["method"]),
            verdict=EligibilityVerdict(entry["verdict"]),
            reasons=tuple(entry["reasons"]),
            area_above_limit_pct=entry["area_above_limit_pct"],
        )
        for entry in item["methods"]
    )
    return str(item["soil_state"]), methods
