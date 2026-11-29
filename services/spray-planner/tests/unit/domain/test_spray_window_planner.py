"""Do horário à janela: agrupamento, ordenação e motivo dominante dos descartes."""

from datetime import timedelta

from spray_planner.domain.rules.daylight_rule import DaylightRule
from spray_planner.domain.rules.delta_t_rule import DeltaTRule
from spray_planner.domain.rules.hourly_rule import AllHourlyRules
from spray_planner.domain.rules.rain_rules import RainAfterRule, RainDuringRule, RainLimits
from spray_planner.domain.rules.wind_rules import GustRule, WindRule
from spray_planner.domain.services.spray_window_planner import SprayWindowPlanner
from spray_planner.domain.value_objects.suitability import ReasonCode, SuitabilityLevel
from tests.builders import BASE_TIME, make_hour, make_series

RAIN = RainLimits(block_mm=0.2, block_probability_pct=60.0, attention_probability_pct=30.0)
PLANNER = SprayWindowPlanner(
    AllHourlyRules(
        (
            DeltaTRule(ideal_min=2.0, ideal_max=8.0, marginal_max=10.0, restricted_max=12.0),
            WindRule(min_kmh=3.0, max_kmh=10.0),
            GustRule(max_kmh=20.0),
            RainDuringRule(RAIN),
            DaylightRule(),
        )
    ),
    RainAfterRule(RAIN, rain_free_hours=2),
)


def test_consecutive_suitable_hours_become_one_window() -> None:
    plan = PLANNER.plan(make_series(6), evaluated_hours=4)

    assert len(plan.windows) == 1
    window = plan.windows[0]
    assert (window.starts_at, window.ends_at) == (BASE_TIME, BASE_TIME + timedelta(hours=4))
    assert window.level is SuitabilityLevel.SUITABLE
    assert window.duration_minutes == 240
    assert plan.discarded == ()


def test_unsuitable_hours_split_windows_and_become_discarded_period() -> None:
    series = make_series(8)
    series[2] = make_hour(2, wind_gust_kmh=47.0)
    series[3] = make_hour(3, wind_gust_kmh=35.0)

    plan = PLANNER.plan(series, evaluated_hours=6)

    assert [(w.starts_at.hour, w.ends_at.hour) for w in plan.windows] == [(6, 8), (10, 12)]
    assert len(plan.discarded) == 1
    period = plan.discarded[0]
    assert (period.starts_at.hour, period.ends_at.hour) == (8, 10)
    assert period.dominant_reason.code is ReasonCode.GUST_TOO_HIGH
    assert period.dominant_reason.measured == 47.0  # a hora mais distante do limite
    assert period.dominant_reason.at == series[2].starts_at


def test_dominant_reason_is_the_most_frequent_and_others_are_listed() -> None:
    series = make_series(5)
    series[0] = make_hour(0, is_day=False, wind_speed_kmh=15.0)
    series[1] = make_hour(1, is_day=False)
    series[2] = make_hour(2, is_day=False)

    plan = PLANNER.plan(series, evaluated_hours=3)

    period = plan.discarded[0]
    assert period.dominant_reason.code is ReasonCode.NIGHT
    assert period.other_codes == (ReasonCode.WIND_TOO_HIGH,)


def test_suitable_windows_come_before_marginal_ones() -> None:
    series = make_series(6)
    series[0] = make_hour(0, wind_speed_kmh=2.0)  # marginal: vento fraco
    series[1] = make_hour(1, wind_gust_kmh=30.0)  # separa as janelas

    plan = PLANNER.plan(series, evaluated_hours=4)

    assert [w.level for w in plan.windows] == [
        SuitabilityLevel.SUITABLE,
        SuitabilityLevel.MARGINAL,
    ]
    marginal = plan.windows[1]
    assert marginal.reasons[0].code is ReasonCode.WIND_TOO_LOW
    assert "confirm_wind_on_site" in marginal.mitigations


def test_rain_after_trims_the_end_of_the_window() -> None:
    series = make_series(8)
    series[5] = make_hour(5, precipitation_mm=2.0)

    plan = PLANNER.plan(series, evaluated_hours=5)

    # Horas 3 e 4 têm a chuva das 11h dentro das 2 horas seguintes.
    assert [(w.starts_at.hour, w.ends_at.hour) for w in plan.windows] == [(6, 9)]
    assert plan.discarded[0].dominant_reason.code is ReasonCode.RAIN_AFTER


def test_gap_in_the_series_breaks_the_window() -> None:
    series = [make_hour(0), make_hour(1), make_hour(3), make_hour(4)]

    plan = PLANNER.plan(series, evaluated_hours=4)

    assert len(plan.windows) == 2


def test_marginal_window_keeps_one_reason_per_code_the_strongest() -> None:
    series = make_series(5, wind_speed_kmh=2.5)
    series[1] = make_hour(1, wind_speed_kmh=0.5)

    plan = PLANNER.plan(series, evaluated_hours=3)

    reasons = plan.windows[0].reasons
    assert [r.code for r in reasons] == [ReasonCode.WIND_TOO_LOW]
    assert reasons[0].measured == 0.5


def test_bad_weather_over_several_days_gives_one_discarded_period_per_day() -> None:
    # BASE_TIME é 06h; 30 horas cruzam a meia-noite uma vez.
    series = make_series(30, wind_speed_kmh=20.0)

    plan = PLANNER.plan(series, evaluated_hours=30)

    assert [(p.starts_at.day, p.starts_at.hour, p.ends_at.hour) for p in plan.discarded] == [
        (1, 6, 0),
        (2, 0, 12),
    ]


def test_no_hours_gives_empty_plan() -> None:
    plan = PLANNER.plan([], evaluated_hours=0)
    assert (plan.windows, plan.discarded) == ((), ())
