"""Portas de leitura de talhões e do histórico de aplicações (o dono é a API)."""

from collections.abc import Sequence
from typing import Protocol

from spray_planner.domain.entities.field import ApplicationRecord, Field


class FieldReader(Protocol):
    """Lê os talhões visíveis para quem pergunta (empresa e escopo de fazendas)."""

    async def list_fields(self, farm_id: str | None = None) -> tuple[Field, ...]:
        """Todos os talhões, ou só os de uma fazenda."""
        ...

    async def get_fields(self, field_ids: Sequence[str]) -> tuple[Field, ...]:
        """Os talhões pedidos que existem; os que faltam são simplesmente omitidos."""
        ...


class ApplicationHistoryReader(Protocol):
    """Lê o histórico de aplicações já feitas."""

    async def last_application(self, field_id: str) -> ApplicationRecord | None:
        """A aplicação mais recente do talhão, ou None se nunca houve."""
        ...
