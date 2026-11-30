"""Casos de uso que o agente pode chamar, entregues prontos pela raiz de composição.

As ferramentas recebem este objeto e chamam `execute`; nunca montam adaptadores
(ADR 0023). Uma ferramenta nova pede um campo novo aqui.
"""

from dataclasses import dataclass

from spray_planner.application.ports.clock import Clock
from spray_planner.application.use_cases.find_field_spray_windows import FindFieldSprayWindows
from spray_planner.application.use_cases.find_spray_windows import FindSprayWindows
from spray_planner.application.use_cases.get_last_application import GetLastApplication
from spray_planner.application.use_cases.list_fields import ListFields
from spray_planner.application.use_cases.recommend_application_method import (
    RecommendApplicationMethod,
)


@dataclass(frozen=True)
class AgentUseCases:
    """Janelas por ponto e por talhão, talhões, última aplicação e indicação de método.

    `clock` é o mesmo relógio dos casos de uso, para o prompt saber o "agora" (nos
    cenários de avaliação, o relógio parado).
    """

    find_spray_windows: FindSprayWindows
    find_field_spray_windows: FindFieldSprayWindows
    list_fields: ListFields
    get_last_application: GetLastApplication
    recommend_application_method: RecommendApplicationMethod
    clock: Clock
