"""Retrato dos talhões enviado pela API (ADR 0026)."""

import asyncio
from datetime import date

from spray_planner.adapters.outbound.fields.snapshot import RequestFieldSnapshot
from spray_planner.domain.value_objects.spray_method import (
    EligibilityVerdict,
    GroundDay,
    MethodEligibility,
    SprayMethod,
)
from tests.builders import make_field

DAY = date(2026, 12, 1)
WET = GroundDay(DAY, "waterlogged", (MethodEligibility(SprayMethod.DRONE, EligibilityVerdict.APT),))


def test_returns_only_the_days_the_api_evaluated() -> None:
    snapshot = RequestFieldSnapshot([make_field("t1", "T1")], ground={"t1": [WET]})

    days = asyncio.run(snapshot.ground_conditions("t1", [DAY, date(2026, 12, 2)]))

    assert days == (WET,)


def test_unknown_field_and_missing_history_are_empty() -> None:
    snapshot = RequestFieldSnapshot([make_field("t1", "T1")])

    assert asyncio.run(snapshot.get_fields(["t1", "x"]))[0].id == "t1"
    assert len(asyncio.run(snapshot.get_fields(["x"]))) == 0
    assert asyncio.run(snapshot.last_application("t1")) is None
    assert asyncio.run(snapshot.ground_conditions("t1", [DAY])) == ()
