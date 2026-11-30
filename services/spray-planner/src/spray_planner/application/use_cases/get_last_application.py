"""Caso de uso: última aplicação de um talhão, com os dias desde ela."""

from spray_planner.application.dto.fields import GetLastApplicationOutput, LastApplicationView
from spray_planner.application.errors import FieldNotFoundError
from spray_planner.application.ports.clock import Clock
from spray_planner.application.ports.field_reader import ApplicationHistoryReader, FieldReader


class GetLastApplication:
    """Busca o talhão e a aplicação mais recente; os dias são contados aqui, não pelo modelo."""

    def __init__(
        self, fields: FieldReader, history: ApplicationHistoryReader, clock: Clock
    ) -> None:
        self._fields = fields
        self._history = history
        self._clock = clock

    async def execute(self, field_id: str) -> GetLastApplicationOutput:
        """Lança `FieldNotFoundError` se o talhão não existe para quem pergunta."""
        found = await self._fields.get_fields((field_id,))
        if not found:
            raise FieldNotFoundError((field_id,))
        field = found[0]
        record = await self._history.last_application(field.id)
        if record is None:
            return GetLastApplicationOutput(field=field, last_application=None)
        days_since = (self._clock.now() - record.applied_at).days
        return GetLastApplicationOutput(
            field=field,
            last_application=LastApplicationView(
                applied_at=record.applied_at,
                product_name=record.product_name,
                product_kind=record.product_kind,
                days_since=max(days_since, 0),
            ),
        )
