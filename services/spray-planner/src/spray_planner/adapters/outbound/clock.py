"""Relógio do sistema."""

from datetime import UTC, datetime


class SystemClock:
    """Instante atual em UTC."""

    def now(self) -> datetime:
        return datetime.now(UTC)
