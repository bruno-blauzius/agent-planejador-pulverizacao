"""Regra de cultura × método: o equipamento precisa servir à arquitetura da lavoura."""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from spray_planner.domain.entities.field import CropRef
from spray_planner.domain.value_objects.spray_method import SprayMethod
from spray_planner.domain.value_objects.suitability import SuitabilityLevel


class CropFitCode(StrEnum):
    """Por que o método não serve à cultura."""

    BOOM_ON_PERENNIAL = "boom_on_perennial_crop"
    AIRBLAST_ON_ANNUAL = "airblast_on_annual_crop"


@dataclass(frozen=True)
class CropFit:
    """Aptidão do método para a cultura, com o motivo quando não serve."""

    level: SuitabilityLevel
    code: CropFitCode | None = None


BOOM_METHODS = frozenset({SprayMethod.TRACTOR_BOOM, SprayMethod.SELF_PROPELLED})


class CropMethodRule:
    """Perenes e arbóreas (café, citros) pedem turbopulverizador, costal ou aéreos; barra
    não alcança a copa. Anuais (grãos) não usam turbopulverizador, feito para lançar a
    calda dentro da copa (docs/dominio/condicoes-pulverizacao.md, seções 6.2 a 6.4).

    Quais culturas são perenes é configuração (`perennial_crop_codes`).
    """

    def __init__(self, perennial_crop_codes: Iterable[str]) -> None:
        self._perennial = frozenset(code.strip() for code in perennial_crop_codes)
        if not self._perennial or "" in self._perennial:
            raise ValueError("perennial crop codes must be non-empty")

    def evaluate(self, crop: CropRef, method: SprayMethod) -> CropFit:
        """Inapto quando o método não serve à arquitetura da cultura; senão, apto."""
        perennial = crop.code in self._perennial
        if perennial and method in BOOM_METHODS:
            return CropFit(SuitabilityLevel.UNSUITABLE, CropFitCode.BOOM_ON_PERENNIAL)
        if not perennial and method is SprayMethod.AIRBLAST:
            return CropFit(SuitabilityLevel.UNSUITABLE, CropFitCode.AIRBLAST_ON_ANNUAL)
        return CropFit(SuitabilityLevel.SUITABLE)
