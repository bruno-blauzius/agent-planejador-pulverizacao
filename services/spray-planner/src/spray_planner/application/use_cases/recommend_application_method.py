"""Caso de uso: indicar o método de aplicação para um talhão, pelas condições."""

from collections.abc import Mapping
from datetime import timedelta

from spray_planner.application.dto.methods import (
    RecommendApplicationMethodInput,
    RecommendApplicationMethodOutput,
)
from spray_planner.application.dto.spray_windows import FindSprayWindowsInput
from spray_planner.application.errors import FieldNotFoundError
from spray_planner.application.ports.field_reader import FieldReader
from spray_planner.application.ports.ground_conditions_reader import GroundConditionsReader
from spray_planner.application.use_cases.find_spray_windows import FindSprayWindows
from spray_planner.domain.rules.crop_method_rule import CropMethodRule
from spray_planner.domain.services.method_ranker import assess_method, rank_methods
from spray_planner.domain.value_objects.spray_method import SprayMethod
from spray_planner.domain.value_objects.suitability import SuitabilityLevel

# Fora do alcance desta versão: o agente diz isso ao usuário em vez de presumir.
NOT_EVALUATED = ("product_label", "buffer_zone", "farm_equipment")


class RecommendApplicationMethod:
    """Avalia os seis métodos para um talhão e os ordena.

    Para cada método: a cultura (regra do domínio), o terreno do dia (veredito da API),
    as janelas de clima com os limites daquele método (`windows_by_method`) e quanto da
    área cabe nelas pela capacidade de referência do método. Os métodos
    que a cultura descarta não consultam o clima. Enquanto não há cadastro de equipamentos
    da fazenda, avalia todos, como a API (ADR 0022, decisão 7).
    """

    def __init__(
        self,
        fields: FieldReader,
        ground: GroundConditionsReader,
        windows_by_method: Mapping[SprayMethod, FindSprayWindows],
        crop_rule: CropMethodRule,
        capacity_ha_per_hour: Mapping[SprayMethod, float],
    ) -> None:
        for name, mapping in (
            ("window planners", windows_by_method),
            ("capacities", capacity_ha_per_hour),
        ):
            missing = set(SprayMethod) - set(mapping)
            if missing:
                raise ValueError(f"{name} missing for: {sorted(missing)}")
        self._fields = fields
        self._ground = ground
        self._windows_by_method = dict(windows_by_method)
        self._crop_rule = crop_rule
        self._capacity = dict(capacity_ha_per_hour)

    async def execute(
        self, request: RecommendApplicationMethodInput
    ) -> RecommendApplicationMethodOutput:
        """Lança `FieldNotFoundError`, `PlanningRequestError` ou `WeatherUnavailableError`."""
        found = await self._fields.get_fields((request.field_id,))
        if not found:
            raise FieldNotFoundError((request.field_id,))
        field = found[0]
        windows_request = FindSprayWindowsInput(
            latitude=field.location.latitude,
            longitude=field.location.longitude,
            days=request.days,
            rain_free_hours=request.rain_free_hours,
        )

        crop_fits = {method: self._crop_rule.evaluate(field.crop, method) for method in SprayMethod}
        weather = {
            method: await self._windows_by_method[method].execute(windows_request)
            for method in SprayMethod
            if crop_fits[method].level is not SuitabilityLevel.UNSUITABLE
        }
        # A agenda do clima é a mesma para todos os métodos; qualquer uma serve de referência.
        reference = next(iter(weather.values()), None) or await self._windows_by_method[
            SprayMethod.KNAPSACK
        ].execute(windows_request)
        first_day = reference.evaluated_from.date()
        last_day = (reference.evaluated_until - timedelta(microseconds=1)).date()
        dates = [first_day + timedelta(days=n) for n in range((last_day - first_day).days + 1)]
        ground_days = await self._ground.ground_conditions(field.id, dates)

        assessments = {
            method: assess_method(
                method,
                crop_fits[method],
                weather[method].windows if method in weather else (),
                ground_days,
                area_ha=float(field.area_ha),
                capacity_ha_per_hour=self._capacity[method],
            )
            for method in SprayMethod
        }
        return RecommendApplicationMethodOutput(
            field=field,
            timezone=reference.timezone,
            evaluated_from=reference.evaluated_from,
            evaluated_until=reference.evaluated_until,
            methods=rank_methods(assessments),
            not_evaluated=NOT_EVALUATED,
        )
