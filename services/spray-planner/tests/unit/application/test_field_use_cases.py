"""ListFields, GetLastApplication e FindFieldSprayWindows com fakes (sem rede e sem LLM)."""

import asyncio
from datetime import timedelta
from decimal import Decimal

import pytest

from spray_planner.application.dto.fields import FindFieldSprayWindowsInput, ListFieldsInput
from spray_planner.application.errors import FieldNotFoundError, PlanningRequestError
from spray_planner.application.use_cases.find_field_spray_windows import (
    FieldWindowsPolicy,
    FindFieldSprayWindows,
)
from spray_planner.application.use_cases.find_spray_windows import (
    FindSprayWindows,
    FindSprayWindowsPolicy,
)
from spray_planner.application.use_cases.get_last_application import GetLastApplication
from spray_planner.application.use_cases.list_fields import ListFields
from spray_planner.domain.entities.field import ApplicationRecord, ProductKind
from spray_planner.domain.rules.hourly_rule import AllHourlyRules
from spray_planner.domain.rules.rain_rules import RainLimits
from spray_planner.domain.rules.wind_rules import WindRule
from tests.builders import BASE_TIME, make_field, make_series
from tests.fakes.field_reader import InMemoryFields
from tests.fakes.weather_forecast_reader import FixedClock, InMemoryWeatherForecastReader

SOY_T1 = make_field("t1", "T1", area_ha="42.5", block="Norte")
SOY_T2 = make_field("t2", "T2", area_ha="38.0", latitude=-24.951, longitude=-53.447)
CORN_T4 = make_field("t4", "T4", crop=("corn_second_season", "Milho safrinha"), area_ha="30.2")
COFFEE_C1 = make_field(
    "c1",
    "C1",
    crop=("coffee_arabica", "Café arábica"),
    area_ha="18.4",
    latitude=-21.30,
    longitude=-46.71,
    farm=("farm-b", "Sítio Boa Esperança"),
)
CATALOG = InMemoryFields(
    fields=(SOY_T2, SOY_T1, CORN_T4, COFFEE_C1),
    applications=(
        ApplicationRecord(
            "t1", BASE_TIME - timedelta(days=20), "Inseticida", ProductKind.INSECTICIDE
        ),
        ApplicationRecord(
            "t1", BASE_TIME - timedelta(days=7, hours=3), "Fungicida", ProductKind.FUNGICIDE
        ),
    ),
)


def listed(**filters: str) -> list[str]:
    result = asyncio.run(ListFields(CATALOG).execute(ListFieldsInput(**filters)))
    return [field.id for field in result.fields]


class TestListFields:
    def test_crop_matches_name_without_accents_or_code(self) -> None:
        assert listed(crop="soja") == ["t1", "t2"]
        assert listed(crop="soybean") == ["t1", "t2"]
        assert listed(crop="cafe") == ["c1"]
        assert listed(crop="safrinha") == ["t4"]

    def test_farm_and_name_filters_combine(self) -> None:
        assert listed(farm="boa esperanca") == ["c1"]
        assert listed(farm="Fazenda A", name="norte") == ["t1"]

    def test_no_filter_lists_everything_ordered_by_farm_and_name(self) -> None:
        assert listed() == ["t1", "t2", "t4", "c1"]

    def test_no_match_is_empty_not_invented(self) -> None:
        result = asyncio.run(ListFields(CATALOG).execute(ListFieldsInput(crop="algodão")))
        assert (result.fields, result.total_area_ha) == ((), Decimal(0))

    def test_total_area_is_summed(self) -> None:
        result = asyncio.run(ListFields(CATALOG).execute(ListFieldsInput(crop="soja")))
        assert result.total_area_ha == Decimal("80.5")


class TestGetLastApplication:
    @staticmethod
    def use_case() -> GetLastApplication:
        return GetLastApplication(CATALOG, CATALOG, FixedClock(BASE_TIME))

    def test_returns_most_recent_with_days_counted(self) -> None:
        result = asyncio.run(self.use_case().execute("t1"))

        assert result.last_application is not None
        assert result.last_application.product_name == "Fungicida"
        assert result.last_application.days_since == 7

    def test_field_without_history(self) -> None:
        assert asyncio.run(self.use_case().execute("t2")).last_application is None

    def test_unknown_field(self) -> None:
        with pytest.raises(FieldNotFoundError) as error:
            asyncio.run(self.use_case().execute("zz"))
        assert error.value.missing_ids == ("zz",)


def field_windows(reader: InMemoryWeatherForecastReader) -> FindFieldSprayWindows:
    find_spray_windows = FindSprayWindows(
        weather=reader,
        clock=FixedClock(BASE_TIME),
        hourly_rule=AllHourlyRules((WindRule(3.0, 10.0),)),
        rain_limits=RainLimits(0.2, 60.0, 30.0),
        policy=FindSprayWindowsPolicy(5, 4, 48, 8),
    )
    return FindFieldSprayWindows(CATALOG, find_spray_windows, FieldWindowsPolicy(3, 0.01))


class TestFindFieldSprayWindows:
    def test_fields_in_the_same_cell_share_one_forecast(self) -> None:
        reader = InMemoryWeatherForecastReader(make_series(30))
        request = FindFieldSprayWindowsInput(("t1", "t2", "c1"), days=1)

        result = asyncio.run(field_windows(reader).execute(request))

        assert [[f.id for f in group.fields] for group in result.groups] == [["t1", "t2"], ["c1"]]
        assert result.groups[0].total_area_ha == Decimal("80.5")
        assert len(reader.requests) == 2

    def test_unknown_fields_are_reported_together(self) -> None:
        reader = InMemoryWeatherForecastReader(make_series(30))
        request = FindFieldSprayWindowsInput(("t1", "x", "y"), days=1)

        with pytest.raises(FieldNotFoundError) as error:
            asyncio.run(field_windows(reader).execute(request))

        assert error.value.missing_ids == ("x", "y")
        assert reader.requests == []

    @pytest.mark.parametrize("field_ids", [(), ("t1", "t2", "t4", "c1")])
    def test_rejects_empty_or_too_many_fields(self, field_ids: tuple[str, ...]) -> None:
        reader = InMemoryWeatherForecastReader(make_series(30))
        request = FindFieldSprayWindowsInput(field_ids, days=1)

        with pytest.raises(PlanningRequestError):
            asyncio.run(field_windows(reader).execute(request))

    def test_duplicate_ids_are_ignored(self) -> None:
        reader = InMemoryWeatherForecastReader(make_series(30))
        request = FindFieldSprayWindowsInput(("t1", "t1"), days=1)

        result = asyncio.run(field_windows(reader).execute(request))

        assert [f.id for f in result.groups[0].fields] == ["t1"]
