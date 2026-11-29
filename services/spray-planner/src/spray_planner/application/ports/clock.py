"""Porta do relógio, para o "agora" ser controlável nos testes."""

from datetime import datetime
from typing import Protocol


class Clock(Protocol):
    """Fornece o instante atual, sempre com fuso."""

    def now(self) -> datetime: ...
