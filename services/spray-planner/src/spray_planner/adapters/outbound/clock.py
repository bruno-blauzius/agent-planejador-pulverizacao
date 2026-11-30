"""Relógios: o do sistema e um parado, para cenários reprodutíveis."""

from dataclasses import dataclass
from datetime import UTC, datetime


class SystemClock:
    """Instante atual em UTC."""

    def now(self) -> datetime:
        return datetime.now(UTC)


@dataclass(frozen=True)
class FixedClock:
    """Relógio parado em `moment` (cenários de avaliação e demonstração)."""

    moment: datetime

    def __post_init__(self) -> None:
        if self.moment.tzinfo is None:
            raise ValueError("moment must be timezone-aware")

    def now(self) -> datetime:
        return self.moment
