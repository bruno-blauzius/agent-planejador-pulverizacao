"""Regras de vento, rajada, chuva e período do dia."""

import pytest

from spray_planner.domain.rules.daylight_rule import DaylightRule
from spray_planner.domain.rules.hourly_rule import AllHourlyRules
from spray_planner.domain.rules.rain_rules import RainAfterRule, RainDuringRule, RainLimits
from spray_planner.domain.rules.wind_rules import GustRule, WindRule
from spray_planner.domain.value_objects.suitability import ReasonCode, SuitabilityLevel
from tests.builders import make_hour, make_series

WIND = WindRule(min_kmh=3.0, max_kmh=10.0)
GUST = GustRule(max_kmh=20.0)
RAIN = RainLimits(block_mm=0.2, block_probability_pct=60.0, attention_probability_pct=30.0)


@pytest.mark.parametrize(
    ("speed", "level"),
    [
        (2.9, SuitabilityLevel.MARGINAL),
        (3.0, SuitabilityLevel.SUITABLE),
        (10.0, SuitabilityLevel.SUITABLE),
        (10.1, SuitabilityLevel.UNSUITABLE),
    ],
)
def test_wind_rule_boundaries(speed: float, level: SuitabilityLevel) -> None:
    assert WIND.evaluate(make_hour(wind_speed_kmh=speed)).level is level


def test_calm_wind_asks_to_confirm_on_site() -> None:
    result = WIND.evaluate(make_hour(wind_speed_kmh=1.0))
    assert result.reasons[0].code is ReasonCode.WIND_TOO_LOW
    assert "confirm_wind_on_site" in result.mitigations


def test_strong_gust_with_average_wind_in_range_is_unsuitable() -> None:
    hour = make_hour(wind_speed_kmh=8.0, wind_gust_kmh=47.0)

    result = AllHourlyRules((WIND, GUST)).evaluate(hour)

    assert result.level is SuitabilityLevel.UNSUITABLE
    reason = result.reasons[0]
    assert (reason.code, reason.measured, reason.limit) == (ReasonCode.GUST_TOO_HIGH, 47.0, 20.0)


def test_gust_at_limit_is_suitable() -> None:
    assert GUST.evaluate(make_hour(wind_gust_kmh=20.0)).level is SuitabilityLevel.SUITABLE


@pytest.mark.parametrize(
    ("millimeters", "probability", "level", "code"),
    [
        (0.0, 0.0, SuitabilityLevel.SUITABLE, None),
        (0.2, 0.0, SuitabilityLevel.UNSUITABLE, ReasonCode.RAIN_DURING),
        (0.1, 29.0, SuitabilityLevel.SUITABLE, None),
        (0.0, 30.0, SuitabilityLevel.MARGINAL, ReasonCode.RAIN_PROBABLE_DURING),
        (0.0, 60.0, SuitabilityLevel.UNSUITABLE, ReasonCode.RAIN_PROBABLE_DURING),
    ],
)
def test_rain_during_rule(
    millimeters: float, probability: float, level: SuitabilityLevel, code: ReasonCode | None
) -> None:
    hour = make_hour(precipitation_mm=millimeters, precipitation_probability_pct=probability)

    result = RainDuringRule(RAIN).evaluate(hour)

    assert result.level is level
    assert [reason.code for reason in result.reasons] == ([code] if code else [])


def test_rain_without_probability_uses_volume_only() -> None:
    hour = make_hour(precipitation_mm=0.0, precipitation_probability_pct=None)
    assert RainDuringRule(RAIN).evaluate(hour).level is SuitabilityLevel.SUITABLE


def test_rain_two_hours_after_blocks_product_needing_four_dry_hours() -> None:
    series = make_series(8)
    series[2] = make_hour(2, precipitation_mm=3.0)

    result = RainAfterRule(RAIN, rain_free_hours=4).evaluate(0, series)

    assert result.level is SuitabilityLevel.UNSUITABLE
    reason = result.reasons[0]
    assert (reason.code, reason.measured, reason.at) == (
        ReasonCode.RAIN_AFTER,
        3.0,
        series[2].starts_at,
    )


def test_rain_after_the_rain_free_period_does_not_block() -> None:
    series = make_series(8)
    series[5] = make_hour(5, precipitation_mm=3.0)

    result = RainAfterRule(RAIN, rain_free_hours=4).evaluate(0, series)

    assert result.level is SuitabilityLevel.SUITABLE


def test_small_showers_add_up_after_application() -> None:
    series = make_series(4, precipitation_mm=0.1)

    result = RainAfterRule(RAIN, rain_free_hours=3).evaluate(0, series)

    assert result.reasons[0].code is ReasonCode.RAIN_AFTER


def test_forecast_shorter_than_rain_free_period_is_marginal() -> None:
    series = make_series(3)

    result = RainAfterRule(RAIN, rain_free_hours=4).evaluate(1, series)

    assert result.level is SuitabilityLevel.MARGINAL
    assert result.reasons[0].code is ReasonCode.RAIN_AFTER_UNKNOWN


def test_night_hour_is_unsuitable() -> None:
    result = DaylightRule().evaluate(make_hour(is_day=False))
    assert result.reasons[0].code is ReasonCode.NIGHT


def test_perfect_hour_passes_all_rules() -> None:
    rules = AllHourlyRules((WIND, GUST, RainDuringRule(RAIN), DaylightRule()))
    assert rules.evaluate(make_hour()).level is SuitabilityLevel.SUITABLE


@pytest.mark.parametrize(
    ("block", "attention"),
    [(30.0, 60.0), (60.0, 0.0), (101.0, 30.0)],
)
def test_rain_limits_validate_probabilities(block: float, attention: float) -> None:
    with pytest.raises(ValueError, match="probabilities"):
        RainLimits(block_mm=0.2, block_probability_pct=block, attention_probability_pct=attention)
