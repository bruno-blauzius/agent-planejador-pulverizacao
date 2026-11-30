"""Caso de uso: janelas de pulverização de vários talhões."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from spray_planner.application.dto.fields import (
    FieldWindowsGroup,
    FindFieldSprayWindowsInput,
    FindFieldSprayWindowsOutput,
)
from spray_planner.application.dto.spray_windows import FindSprayWindowsInput
from spray_planner.application.errors import FieldNotFoundError, PlanningRequestError
from spray_planner.application.ports.field_reader import FieldReader
from spray_planner.application.use_cases.find_spray_windows import FindSprayWindows
from spray_planner.domain.entities.field import Field


@dataclass(frozen=True)
class FieldWindowsPolicy:
    """Quantos talhões por pedido e o tamanho da célula de previsão (graus).

    Talhões na mesma célula recebem a mesma previsão e são respondidos juntos, o que
    evita repetir janelas idênticas na saída da ferramenta.
    """

    max_fields: int
    forecast_cell_degrees: float

    def __post_init__(self) -> None:
        if self.max_fields < 1:
            raise ValueError("max_fields must be at least 1")
        if not 0 < self.forecast_cell_degrees <= 1:
            raise ValueError("forecast cell must be between 0 and 1 degree")


class FindFieldSprayWindows:
    """Agrupa os talhões por célula de previsão e busca as janelas uma vez por célula."""

    def __init__(
        self,
        fields: FieldReader,
        find_spray_windows: FindSprayWindows,
        policy: FieldWindowsPolicy,
    ) -> None:
        self._fields = fields
        self._find_spray_windows = find_spray_windows
        self._policy = policy

    async def execute(self, request: FindFieldSprayWindowsInput) -> FindFieldSprayWindowsOutput:
        """Lança `FieldNotFoundError`, `PlanningRequestError` ou `WeatherUnavailableError`."""
        field_ids = tuple(dict.fromkeys(request.field_ids))
        if not field_ids:
            raise PlanningRequestError("at least one field is required")
        if len(field_ids) > self._policy.max_fields:
            raise PlanningRequestError(f"at most {self._policy.max_fields} fields per request")

        fields = await self._ordered_fields(field_ids)
        groups: list[FieldWindowsGroup] = []
        for cell_fields in self._by_cell(fields):
            anchor = cell_fields[0].location
            windows = await self._find_spray_windows.execute(
                FindSprayWindowsInput(
                    latitude=anchor.latitude,
                    longitude=anchor.longitude,
                    days=request.days,
                    rain_free_hours=request.rain_free_hours,
                )
            )
            groups.append(
                FieldWindowsGroup(
                    fields=cell_fields,
                    total_area_ha=sum((f.area_ha for f in cell_fields), Decimal(0)),
                    windows=windows,
                )
            )
        return FindFieldSprayWindowsOutput(groups=tuple(groups))

    async def _ordered_fields(self, field_ids: tuple[str, ...]) -> tuple[Field, ...]:
        by_id = {field.id: field for field in await self._fields.get_fields(field_ids)}
        missing = tuple(field_id for field_id in field_ids if field_id not in by_id)
        if missing:
            raise FieldNotFoundError(missing)
        return tuple(by_id[field_id] for field_id in field_ids)

    def _by_cell(self, fields: Sequence[Field]) -> list[tuple[Field, ...]]:
        cells: dict[tuple[int, int], list[Field]] = {}
        size = self._policy.forecast_cell_degrees
        for field in fields:
            key = (
                round(field.location.latitude / size),
                round(field.location.longitude / size),
            )
            cells.setdefault(key, []).append(field)
        return [tuple(cell) for cell in cells.values()]
