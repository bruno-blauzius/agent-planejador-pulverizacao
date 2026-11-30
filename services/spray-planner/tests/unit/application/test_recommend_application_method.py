"""RecommendApplicationMethod com fakes (sem rede e sem LLM)."""

import asyncio
from datetime import timedelta

import pytest

from spray_planner.application.dto.methods import RecommendApplicationMethodInput
from spray_planner.application.errors import FieldNotFoundError
from spray_planner.application.use_cases.find_spray_windows import (
    FindSprayWindows,
    FindSprayWindowsPolicy,
)
from spray_planner.application.use_cases.recommend_application_method import (
    RecommendApplicationMethod,
)
from spray_planner.domain.rules.crop_method_rule import CropMethodRule
from spray_planner.domain.rules.hourly_rule import AllHourlyRules
from spray_planner.domain.rules.rain_rules import RainLimits
from spray_planner.domain.rules.wind_rules import WindRule
from spray_planner.domain.value_objects.spray_method import (
    EligibilityVerdict,
    MethodEligibility,
    SprayMethod,
)
from spray_planner.domain.value_objects.suitability import SuitabilityLevel
from tests.builders import BASE_TIME, make_field, make_series
from tests.fakes.field_reader import InMemoryFields
from tests.fakes.ground_reader import FixedGround
from tests.fakes.weather_forecast_reader import FixedClock, InMemoryWeatherForecastReader

SOY = make_field("t1", "T1", area_ha="40")
CATALOG = InMemoryFields(fields=(SOY,))
CAPACITY = dict.fromkeys(SprayMethod, 12.0) | {SprayMethod.KNAPSACK: 0.3}
WATERLOGGED = tuple(
    MethodEligibility(m, EligibilityVerdict.UNFIT, ("soil_waterlogged",))
    if m in (SprayMethod.TRACTOR_BOOM, SprayMethod.SELF_PROPELLED, SprayMethod.AIRBLAST)
    else MethodEligibility(m, EligibilityVerdict.APT)
    for m in SprayMethod
)


def planner(reader: InMemoryWeatherForecastReader, wind_max: float = 10.0) -> FindSprayWindows:
    return FindSprayWindows(
        weather=reader,
        clock=FixedClock(BASE_TIME),
        hourly_rule=AllHourlyRules((WindRule(3.0, wind_max),)),
        rain_limits=RainLimits(0.2, 60.0, 30.0),
        policy=FindSprayWindowsPolicy(5, 0, 48, 8),
    )


def use_case(
    reader: InMemoryWeatherForecastReader, ground: FixedGround
) -> RecommendApplicationMethod:
    windows_by_method = {method: planner(reader) for method in SprayMethod}
    # O drone tem vento máximo menor: com vento de 9 km/h, não tem janela.
    windows_by_method[SprayMethod.DRONE] = planner(reader, wind_max=8.0)
    return RecommendApplicationMethod(
        fields=CATALOG,
        ground=ground,
        windows_by_method=windows_by_method,
        crop_rule=CropMethodRule(["coffee_arabica"]),
        capacity_ha_per_hour=CAPACITY,
    )


def test_waterlogged_soil_leaves_only_light_and_aerial_methods() -> None:
    reader = InMemoryWeatherForecastReader(make_series(24, wind_speed_kmh=6.0))
    output = asyncio.run(
        use_case(reader, FixedGround({"t1": WATERLOGGED})).execute(
            RecommendApplicationMethodInput("t1", days=1)
        )
    )

    levels = {item.method: item.level for item in output.methods}
    assert levels[SprayMethod.TRACTOR_BOOM] is SuitabilityLevel.UNSUITABLE
    assert levels[SprayMethod.DRONE] is SuitabilityLevel.SUITABLE
    assert output.methods[0].method is SprayMethod.DRONE  # cobre 40 ha; o costal não


def test_method_weather_limits_apply_per_method() -> None:
    reader = InMemoryWeatherForecastReader(make_series(24, wind_speed_kmh=9.0))
    apt = tuple(MethodEligibility(m, EligibilityVerdict.APT) for m in SprayMethod)
    output = asyncio.run(
        use_case(reader, FixedGround({"t1": apt})).execute(
            RecommendApplicationMethodInput("t1", days=1)
        )
    )

    levels = {item.method: item.level for item in output.methods}
    assert levels[SprayMethod.TRACTOR_BOOM] is SuitabilityLevel.SUITABLE
    assert levels[SprayMethod.DRONE] is SuitabilityLevel.UNSUITABLE


def test_asks_ground_for_every_evaluated_day() -> None:
    reader = InMemoryWeatherForecastReader(make_series(48))
    ground = FixedGround({})

    asyncio.run(use_case(reader, ground).execute(RecommendApplicationMethodInput("t1", days=2)))

    first_day = BASE_TIME.date()
    # 48 horas a partir das 06h tocam três dias de calendário.
    assert ground.requested_days[0] == tuple(first_day + timedelta(days=n) for n in range(3))


def test_unknown_field_is_reported() -> None:
    reader = InMemoryWeatherForecastReader(make_series(24))
    with pytest.raises(FieldNotFoundError):
        asyncio.run(
            use_case(reader, FixedGround({})).execute(RecommendApplicationMethodInput("x", 1))
        )


def test_every_method_needs_a_planner_and_a_capacity() -> None:
    reader = InMemoryWeatherForecastReader(make_series(24))
    with pytest.raises(ValueError, match="capacities missing"):
        RecommendApplicationMethod(
            fields=CATALOG,
            ground=FixedGround({}),
            windows_by_method={method: planner(reader) for method in SprayMethod},
            crop_rule=CropMethodRule(["coffee_arabica"]),
            capacity_ha_per_hour={SprayMethod.DRONE: 8.0},
        )
