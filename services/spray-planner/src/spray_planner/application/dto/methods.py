"""Entrada e saída do caso de uso RecommendApplicationMethod."""

from dataclasses import dataclass
from datetime import datetime

from spray_planner.domain.entities.field import Field
from spray_planner.domain.services.method_ranker import MethodAssessment


@dataclass(frozen=True)
class RecommendApplicationMethodInput:
    """Talhão, horizonte em dias e o período sem chuva do produto, se conhecido."""

    field_id: str
    days: int
    rain_free_hours: int | None = None


@dataclass(frozen=True)
class RecommendApplicationMethodOutput:
    """Métodos do mais ao menos indicado para o talhão, com as janelas de cada um.

    `not_evaluated` lista o que esta versão não confere (bula, zona tampão, equipamentos
    cadastrados na fazenda), para o agente dizer isso em vez de presumir.
    """

    field: Field
    timezone: str
    evaluated_from: datetime
    evaluated_until: datetime
    methods: tuple[MethodAssessment, ...]
    not_evaluated: tuple[str, ...]
