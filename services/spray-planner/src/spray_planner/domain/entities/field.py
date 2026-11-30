"""Talhão, como o planejador o enxerga (o dono dos dados é a API)."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from spray_planner.domain.value_objects.coordinates import Coordinates


@dataclass(frozen=True)
class CropRef:
    """Cultura do talhão: código estável (`soybean`) e nome de exibição (`Soja`)."""

    code: str
    name: str

    def __post_init__(self) -> None:
        if not self.code.strip() or not self.name.strip():
            raise ValueError("crop code and name are required")


@dataclass(frozen=True)
class Field:
    """Talhão com o que o planejador precisa: onde fica, quanto mede e o que tem plantado.

    `location` é um ponto representativo dentro do talhão, usado para a previsão.
    A área é `Decimal` porque vem de `numeric` na API e entra em contas de capacidade.
    """

    id: str
    farm_id: str
    farm_name: str
    name: str
    crop: CropRef
    area_ha: Decimal
    location: Coordinates
    block: str | None = None
    variety: str | None = None

    def __post_init__(self) -> None:
        if not self.id.strip() or not self.farm_id.strip() or not self.name.strip():
            raise ValueError("field id, farm id and name are required")
        if self.area_ha <= 0:
            raise ValueError(f"field area must be positive: {self.area_ha}")


class ProductKind(StrEnum):
    """Tipo de produto aplicado (mesmos valores do `ProductKind` da API)."""

    FUNGICIDE = "fungicide"
    INSECTICIDE = "insecticide"
    HERBICIDE = "herbicide"
    FOLIAR = "foliar"
    OTHER = "other"


@dataclass(frozen=True)
class ApplicationRecord:
    """Uma aplicação já feita num talhão (histórico, somente leitura)."""

    field_id: str
    applied_at: datetime
    product_name: str
    product_kind: ProductKind

    def __post_init__(self) -> None:
        if self.applied_at.tzinfo is None:
            raise ValueError("applied_at must be timezone-aware")
        if not self.product_name.strip():
            raise ValueError("product name is required")
