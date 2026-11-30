"""Ferramentas do agente sobre os casos de uso reais e os cenários (sem rede e sem LLM)."""

import asyncio
import json
from typing import Any

import pytest
from pydantic import ValidationError

from spray_planner.adapters.inbound.agent.tools import make_tools
from spray_planner.config import Settings
from spray_planner.main import build_agent_use_cases_for_scenario

EXPECTED_TOOLS = {
    "find_spray_windows",
    "find_field_spray_windows",
    "list_fields",
    "get_last_application",
    "recommend_application_method",
}


def call(tool_name: str, args: dict[str, Any], scenario: str = "ideal_week") -> dict[str, Any]:
    tools = {
        t.name: t for t in make_tools(build_agent_use_cases_for_scenario(Settings(), scenario))
    }
    result: dict[str, Any] = json.loads(asyncio.run(tools[tool_name].ainvoke(args)))
    return result


def test_exposes_the_tools_with_versioned_descriptions() -> None:
    tools = make_tools(build_agent_use_cases_for_scenario(Settings(), "ideal_week"))

    assert {t.name for t in tools} == EXPECTED_TOOLS
    assert all(len(t.description) > 80 for t in tools)


def test_list_fields_filters_by_crop_in_free_text() -> None:
    result = call("list_fields", {"crop": "soja"})

    assert result["count"] == 3
    assert result["total_area_ha"] == 135.5
    assert [f["name"] for f in result["fields"]] == ["T1", "T2", "T3"]


def test_point_windows_are_compact_and_local() -> None:
    result = call("find_spray_windows", {"latitude": -24.95, "longitude": -53.45, "days": 2})

    first = result["windows"][0]
    assert (first["date"], first["weekday"], first["start"], first["end"]) == (
        "2026-12-01",
        "terça-feira",
        "08:00",
        "19:00",
    )
    assert first["suitability"] == "suitable"
    assert "hours" not in result  # nunca a série horária


def test_field_windows_group_fields_sharing_the_forecast() -> None:
    result = call(
        "find_field_spray_windows",
        {"field_ids": ["fld-sr-t1", "fld-sr-t2", "fld-be-c1"], "days": 1},
    )

    assert [[f["name"] for f in g["fields"]] for g in result["groups"]] == [["T1", "T2"], ["C1"]]


def test_discarded_period_explains_with_value_and_limit() -> None:
    result = call(
        "find_spray_windows",
        {"latitude": -24.95, "longitude": -53.45, "days": 1},
        scenario="gusty_afternoon",
    )

    gust = next(p for p in result["discarded"] if p["main_reason"]["code"] == "gust_too_high")
    assert (gust["main_reason"]["measured"], gust["main_reason"]["limit"]) == (38.0, 25.0)


def test_last_application_has_days_already_counted() -> None:
    result = call("get_last_application", {"field_id": "fld-sr-t1"})

    assert result["last_application"]["product_name"] == "Fungicida FG-12"
    assert result["last_application"]["days_since"] == 6


def test_weather_outage_becomes_honest_error() -> None:
    result = call(
        "find_field_spray_windows", {"field_ids": ["fld-sr-t1"], "days": 1}, "weather_down"
    )
    assert result["error"] == "weather_unavailable"


def test_unknown_field_becomes_error_with_ids() -> None:
    result = call("get_last_application", {"field_id": "fld-nope"})
    assert (result["error"], result["missing_ids"]) == ("field_not_found", ["fld-nope"])


def test_horizon_beyond_configuration_is_invalid_request() -> None:
    result = call("find_spray_windows", {"latitude": -24.95, "longitude": -53.45, "days": 6})
    assert result["error"] == "invalid_request"


def test_malformed_arguments_are_rejected_by_the_schema() -> None:
    with pytest.raises(ValidationError):
        call("find_spray_windows", {"latitude": -124.0, "longitude": -53.45, "days": 1})


def test_method_recommendation_ranks_boom_first_for_soy_and_flags_slope() -> None:
    result = call("recommend_application_method", {"field_id": "fld-sr-t3", "days": 2})

    methods = {m["method"]: m for m in result["methods"]}
    assert result["methods"][0]["method"] == "tractor_boom"
    assert methods["self_propelled"]["suitability"] == "marginal"
    assert methods["self_propelled"]["ground_issues"][0]["reasons"] == ["slope_restricted"]
    assert methods["self_propelled"]["ground_issues"][0]["area_above_slope_limit_pct"] == 17.0
    assert methods["airblast"]["crop_issue"] == "airblast_on_annual_crop"
    assert methods["knapsack"]["coverage"]["covers_area"] is False
    assert result["not_evaluated"] == ["product_label", "buffer_zone", "farm_equipment"]


def test_method_recommendation_for_unknown_field_is_error() -> None:
    result = call("recommend_application_method", {"field_id": "nope", "days": 2})
    assert result["error"] == "field_not_found"
