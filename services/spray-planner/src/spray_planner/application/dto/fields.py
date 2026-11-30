"""Entrada e saída dos casos de uso de talhões."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from spray_planner.application.dto.spray_windows import FindSprayWindowsOutput
from spray_planner.domain.entities.field import Field, ProductKind


@dataclass(frozen=True)
class ListFieldsInput:
    """Filtros opcionais, em texto livre: fazenda (id ou nome), cultura (código ou nome)
    e talhão (id, nome ou bloco). Comparação sem acento nem maiúsculas."""

    farm: str | None = None
    crop: str | None = None
    name: str | None = None


@dataclass(frozen=True)
class ListFieldsOutput:
    """Talhões encontrados, ordenados por fazenda e nome, e a área somada."""

    fields: tuple[Field, ...]
    total_area_ha: Decimal


@dataclass(frozen=True)
class LastApplicationView:
    """Última aplicação com os dias já contados, para o agente não fazer a conta."""

    applied_at: datetime
    product_name: str
    product_kind: ProductKind
    days_since: int


@dataclass(frozen=True)
class GetLastApplicationOutput:
    """O talhão e a última aplicação (None se nunca houve)."""

    field: Field
    last_application: LastApplicationView | None


@dataclass(frozen=True)
class FindFieldSprayWindowsInput:
    """Talhões, horizonte em dias e o período sem chuva do produto, se conhecido."""

    field_ids: tuple[str, ...]
    days: int
    rain_free_hours: int | None = None


@dataclass(frozen=True)
class FieldWindowsGroup:
    """Talhões que compartilham a mesma previsão (mesma célula) e, portanto, as mesmas janelas."""

    fields: tuple[Field, ...]
    total_area_ha: Decimal
    windows: FindSprayWindowsOutput


@dataclass(frozen=True)
class FindFieldSprayWindowsOutput:
    """Um grupo por célula de previsão, na ordem dos talhões pedidos."""

    groups: tuple[FieldWindowsGroup, ...]
