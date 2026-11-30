"""Caso de uso: talhões por fazenda, cultura ou nome, a partir de texto livre."""

from decimal import Decimal

from spray_planner.application.dto.fields import ListFieldsInput, ListFieldsOutput
from spray_planner.application.ports.field_reader import FieldReader
from spray_planner.application.text_matching import matches


class ListFields:
    """Filtra os talhões visíveis por fazenda, cultura e nome (sem acento nem maiúsculas).

    "talhões de soja" casa com o nome "Soja" e com o código `soybean`; "safrinha" casa
    com "Milho safrinha". Nunca inventa talhão: sem resultado, devolve a lista vazia.
    """

    def __init__(self, fields: FieldReader) -> None:
        self._fields = fields

    async def execute(self, request: ListFieldsInput) -> ListFieldsOutput:
        """Talhões que casam com todos os filtros dados."""
        found = tuple(
            field
            for field in await self._fields.list_fields()
            if matches(request.farm, field.farm_id, field.farm_name)
            and matches(request.crop, field.crop.code, field.crop.name)
            and matches(request.name, field.id, field.name, field.block)
        )
        ordered = tuple(sorted(found, key=lambda field: (field.farm_name, field.name)))
        return ListFieldsOutput(
            fields=ordered, total_area_ha=sum((f.area_ha for f in ordered), Decimal(0))
        )
