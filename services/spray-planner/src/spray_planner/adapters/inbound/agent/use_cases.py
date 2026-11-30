"""Casos de uso que o agente pode chamar, entregues prontos pela raiz de composição.

As ferramentas recebem este objeto e chamam `execute`; nunca montam adaptadores
(ADR 0023). Uma ferramenta nova pede um campo novo aqui.
"""

from dataclasses import dataclass

from spray_planner.application.use_cases.find_field_spray_windows import FindFieldSprayWindows
from spray_planner.application.use_cases.find_spray_windows import FindSprayWindows
from spray_planner.application.use_cases.get_last_application import GetLastApplication
from spray_planner.application.use_cases.list_fields import ListFields


@dataclass(frozen=True)
class AgentUseCases:
    """Janelas por ponto e por talhão, consulta de talhões e da última aplicação."""

    find_spray_windows: FindSprayWindows
    find_field_spray_windows: FindFieldSprayWindows
    list_fields: ListFields
    get_last_application: GetLastApplication
