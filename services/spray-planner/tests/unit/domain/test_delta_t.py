"""Delta T: fórmula de Stull e faixas da regra (docs/dominio, seção 12.1)."""

import pytest

from spray_planner.domain.rules.delta_t_rule import DeltaTRule
from spray_planner.domain.value_objects.delta_t import DeltaT
from spray_planner.domain.value_objects.suitability import ReasonCode, SuitabilityLevel
from tests.builders import make_hour

RULE = DeltaTRule(ideal_min=2.0, ideal_max=8.0, marginal_max=10.0, restricted_max=12.0)


@pytest.mark.parametrize(
    ("temperature", "humidity", "expected"),
    [
        (15, 95, 0.6),
        (18, 90, 1.2),
        (22, 75, 3.2),
        (26, 70, 4.1),
        (25, 60, 5.5),
        (30, 55, 6.8),
        (28, 50, 7.4),
        (30, 40, 9.6),
        (32, 35, 11.0),
        (35, 25, 14.2),
    ],
)
def test_stull_formula_matches_reference_table(
    temperature: float, humidity: float, expected: float
) -> None:
    delta_t = DeltaT.from_temperature_and_humidity(temperature, humidity)
    assert delta_t.celsius == pytest.approx(expected, abs=0.1)


def test_wet_bulb_slightly_above_dry_bulb_is_zero_not_error() -> None:
    assert DeltaT.from_wet_bulb(20.0, 20.05).celsius == 0.0


def test_negative_delta_t_is_rejected() -> None:
    with pytest.raises(ValueError, match="negative"):
        DeltaT(-0.1)


def test_humidity_out_of_range_is_rejected() -> None:
    with pytest.raises(ValueError, match="humidity"):
        DeltaT.from_temperature_and_humidity(25, 101)


def test_hour_without_wet_bulb_falls_back_to_stull() -> None:
    hour = make_hour(temperature_c=22.0, relative_humidity_pct=75.0, wet_bulb_c=None)
    assert hour.delta_t.celsius == pytest.approx(3.2, abs=0.1)


@pytest.mark.parametrize(
    ("wet_bulb", "level", "code"),
    [
        (18.1, SuitabilityLevel.UNSUITABLE, ReasonCode.DELTA_T_TOO_LOW),  # 1.9
        (18.0, SuitabilityLevel.SUITABLE, None),  # 2.0: limite inferior é apto
        (12.0, SuitabilityLevel.SUITABLE, None),  # 8.0: limite superior é apto
        (11.9, SuitabilityLevel.MARGINAL, ReasonCode.DELTA_T_MARGINAL),  # 8.1
        (10.0, SuitabilityLevel.MARGINAL, ReasonCode.DELTA_T_MARGINAL),  # 10.0
        (9.9, SuitabilityLevel.MARGINAL, ReasonCode.DELTA_T_RESTRICTED),  # 10.1
        (8.0, SuitabilityLevel.MARGINAL, ReasonCode.DELTA_T_RESTRICTED),  # 12.0
        (7.9, SuitabilityLevel.UNSUITABLE, ReasonCode.DELTA_T_TOO_HIGH),  # 12.1
    ],
)
def test_delta_t_rule_boundaries(
    wet_bulb: float, level: SuitabilityLevel, code: ReasonCode | None
) -> None:
    result = RULE.evaluate(make_hour(temperature_c=20.0, wet_bulb_c=wet_bulb))

    assert result.level is level
    assert [reason.code for reason in result.reasons] == ([code] if code else [])


def test_marginal_delta_t_suggests_coarser_droplets() -> None:
    result = RULE.evaluate(make_hour(temperature_c=20.0, wet_bulb_c=11.0))  # 9.0
    assert "coarser_droplets" in result.mitigations


def test_reason_carries_measured_value_and_limit() -> None:
    result = RULE.evaluate(make_hour(temperature_c=35.0, wet_bulb_c=20.8))  # 14.2
    reason = result.reasons[0]
    assert (reason.measured, reason.limit, reason.unit) == (14.2, 12.0, "°C")


def test_limits_must_be_ascending() -> None:
    with pytest.raises(ValueError, match="ascending"):
        DeltaTRule(ideal_min=2.0, ideal_max=10.0, marginal_max=8.0, restricted_max=12.0)
