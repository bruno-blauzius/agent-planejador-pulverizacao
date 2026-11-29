"""Entrada e saída do caso de uso FindSprayWindows."""

from dataclasses import dataclass
from datetime import datetime

from spray_planner.domain.value_objects.coordinates import Coordinates
from spray_planner.domain.value_objects.spray_window import DiscardedPeriod, SprayWindow


@dataclass(frozen=True)
class FindSprayWindowsInput:
    """Onde e por quantos dias procurar janelas.

    `rain_free_hours` é o período sem chuva exigido pelo produto, quando conhecido;
    sem ele vale o padrão da configuração.
    """

    latitude: float
    longitude: float
    days: int
    rain_free_hours: int | None = None


@dataclass(frozen=True)
class FindSprayWindowsOutput:
    """Janelas agrupadas e resumo dos períodos descartados, nunca a série horária.

    `windows` vem ordenada (aptas antes de marginais, depois as mais próximas) e limitada
    a `max_windows` da configuração; `windows_omitted` diz quantas ficaram de fora.
    `evaluated_until` pode ser anterior ao pedido se a previsão acabar antes.
    """

    location: Coordinates
    timezone: str
    evaluated_from: datetime
    evaluated_until: datetime
    rain_free_hours: int
    windows: tuple[SprayWindow, ...]
    windows_omitted: int
    discarded: tuple[DiscardedPeriod, ...]
