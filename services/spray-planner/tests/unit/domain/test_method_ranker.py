"""Regra de cultura × método, cobertura da área e ordem dos métodos (sem LLM)."""

from datetime import timedelta

import pytest

from spray_planner.domain.entities.field import CropRef
from spray_planner.domain.rules.crop_method_rule import CropFitCode, CropMethodRule
from spray_planner.domain.services.method_ranker import (
    AreaCoverage,
    MethodAssessment,
    assess_method,
    rank_methods,
)
from spray_planner.domain.value_objects.spray_method import (
    EligibilityVerdict,
    GroundDay,
    MethodEligibility,
    SprayMethod,
)
from spray_planner.domain.value_objects.spray_window import SprayWindow
from spray_planner.domain.value_objects.suitability import SuitabilityLevel
from tests.builders import BASE_TIME

SOY = CropRef("soybean", "Soja")
COFFEE = CropRef("coffee_arabica", "Café arábica")
RULE = CropMethodRule(["coffee_arabica", "coffee_conilon"])
DAY = BASE_TIME.date()
WINDOW = SprayWindow(BASE_TIME, BASE_TIME + timedelta(hours=4), SuitabilityLevel.SUITABLE, (), ())


def ground(method: SprayMethod, verdict: EligibilityVerdict, *reasons: str) -> GroundDay:
    return GroundDay(DAY, "ideal", (MethodEligibility(method, verdict, reasons),))


class TestCropMethodRule:
    @pytest.mark.parametrize("method", [SprayMethod.TRACTOR_BOOM, SprayMethod.SELF_PROPELLED])
    def test_boom_does_not_serve_perennial_crops(self, method: SprayMethod) -> None:
        fit = RULE.evaluate(COFFEE, method)
        assert (fit.level, fit.code) == (
            SuitabilityLevel.UNSUITABLE,
            CropFitCode.BOOM_ON_PERENNIAL,
        )

    def test_airblast_does_not_serve_annual_crops(self) -> None:
        assert RULE.evaluate(SOY, SprayMethod.AIRBLAST).code is CropFitCode.AIRBLAST_ON_ANNUAL

    @pytest.mark.parametrize("method", [SprayMethod.KNAPSACK, SprayMethod.DRONE])
    def test_light_and_aerial_methods_serve_any_crop(self, method: SprayMethod) -> None:
        assert RULE.evaluate(COFFEE, method).level is SuitabilityLevel.SUITABLE
        assert RULE.evaluate(SOY, method).level is SuitabilityLevel.SUITABLE

    def test_requires_perennial_codes(self) -> None:
        with pytest.raises(ValueError, match="perennial"):
            CropMethodRule([])


class TestAreaCoverage:
    def test_window_long_enough_covers_area(self) -> None:
        coverage = AreaCoverage(area_ha=40.0, capacity_ha_per_hour=12.0, usable_minutes=240)
        assert (coverage.covers_area, coverage.hours_needed, coverage.coverable_area_ha) == (
            True,
            3.3,
            40.0,
        )

    def test_short_window_covers_part(self) -> None:
        coverage = AreaCoverage(area_ha=40.0, capacity_ha_per_hour=0.3, usable_minutes=240)
        assert (coverage.covers_area, coverage.coverable_area_ha) == (False, 1.2)

    def test_rejects_non_positive_capacity(self) -> None:
        with pytest.raises(ValueError, match="capacity"):
            AreaCoverage(area_ha=40.0, capacity_ha_per_hour=0.0, usable_minutes=60)


class TestAssessMethod:
    def test_unfit_ground_removes_the_window(self) -> None:
        method = SprayMethod.TRACTOR_BOOM
        result = assess_method(
            method,
            RULE.evaluate(SOY, method),
            (WINDOW,),
            (ground(method, EligibilityVerdict.UNFIT, "soil_waterlogged"),),
            40.0,
            12.0,
        )
        assert (result.level, result.windows, result.windows_lost_to_ground) == (
            SuitabilityLevel.UNSUITABLE,
            (),
            1,
        )

    def test_attention_ground_keeps_window_as_marginal(self) -> None:
        method = SprayMethod.SELF_PROPELLED
        result = assess_method(
            method,
            RULE.evaluate(SOY, method),
            (WINDOW,),
            (ground(method, EligibilityVerdict.ATTENTION, "slope_restricted"),),
            40.0,
            30.0,
        )
        assert result.level is SuitabilityLevel.MARGINAL
        assert result.suitable_minutes == 0
        assert result.coverage.covers_area  # a janela marginal ainda conta para a área

    def test_crop_mismatch_skips_weather_and_ground(self) -> None:
        method = SprayMethod.AIRBLAST
        result = assess_method(method, RULE.evaluate(SOY, method), (WINDOW,), (), 40.0, 2.5)
        assert (result.level, result.windows) == (SuitabilityLevel.UNSUITABLE, ())

    def test_missing_ground_data_is_attention_not_apt(self) -> None:
        method = SprayMethod.TRACTOR_BOOM
        result = assess_method(method, RULE.evaluate(SOY, method), (WINDOW,), (), 40.0, 12.0)
        assert result.level is SuitabilityLevel.MARGINAL


def test_rank_prefers_level_then_coverage_then_least_sensitive() -> None:
    def assessed(method: SprayMethod, capacity: float) -> MethodAssessment:
        apt = (ground(method, EligibilityVerdict.APT),)
        return assess_method(method, RULE.evaluate(SOY, method), (WINDOW,), apt, 40.0, capacity)

    assessments = {
        SprayMethod.KNAPSACK: assessed(SprayMethod.KNAPSACK, 0.3),  # não cobre 40 ha
        SprayMethod.DRONE: assessed(SprayMethod.DRONE, 12.0),
        SprayMethod.TRACTOR_BOOM: assessed(SprayMethod.TRACTOR_BOOM, 12.0),
        SprayMethod.AIRBLAST: assessed(SprayMethod.AIRBLAST, 2.5),  # cultura inapta
    }

    ranked = [item.method for item in rank_methods(assessments)]

    assert ranked == [
        SprayMethod.TRACTOR_BOOM,  # cobre e é menos sensível ao tempo que o drone
        SprayMethod.DRONE,
        SprayMethod.KNAPSACK,
        SprayMethod.AIRBLAST,
    ]
