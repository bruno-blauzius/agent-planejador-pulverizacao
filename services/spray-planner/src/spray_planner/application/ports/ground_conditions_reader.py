"""Porta de leitura do veredito do terreno (relevo e solo) por método e dia.

O dono do cálculo é a API (ADR 0021 e ADR 0022, `GET .../trafficability`): o planejador
lê o veredito pronto e nunca o recalcula.
"""

from collections.abc import Sequence
from datetime import date
from typing import Protocol

from spray_planner.domain.value_objects.spray_method import GroundDay


class GroundConditionsReader(Protocol):
    """Lê, para um talhão, o estado do solo e o veredito de cada método nos dias pedidos."""

    async def ground_conditions(self, field_id: str, days: Sequence[date]) -> tuple[GroundDay, ...]:
        """Um `GroundDay` por dia que a fonte cobre; dias sem dado ficam de fora."""
        ...
