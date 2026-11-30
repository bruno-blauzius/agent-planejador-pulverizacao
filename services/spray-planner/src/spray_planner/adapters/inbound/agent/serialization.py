"""Saída das ferramentas: JSON compacto, sem a série horária (CLAUDE.md, regra 4 dos agentes).

Tudo que é conta já vem pronto do caso de uso (duração, área somada, dias desde a
última aplicação); aqui só se escolhe o formato. Horários ficam no fuso do local,
separados em data, dia da semana e hora, para o modelo não converter nada.
"""

import json
from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any

from spray_planner.application.dto.fields import (
    FindFieldSprayWindowsOutput,
    GetLastApplicationOutput,
    ListFieldsOutput,
)
from spray_planner.application.dto.methods import RecommendApplicationMethodOutput
from spray_planner.application.dto.spray_windows import FindSprayWindowsOutput
from spray_planner.domain.entities.field import Field
from spray_planner.domain.services.method_ranker import MethodAssessment
from spray_planner.domain.value_objects.spray_method import EligibilityVerdict
from spray_planner.domain.value_objects.spray_window import DiscardedPeriod, SprayWindow
from spray_planner.domain.value_objects.suitability import Reason

# Janelas por método na saída da indicação: as primeiras bastam para o agente comparar.
WINDOWS_PER_METHOD = 4

WEEKDAYS = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)


def to_json(payload: Mapping[str, Any]) -> str:
    """JSON sem espaços supérfluos e com acentos legíveis (menos tokens)."""
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def spray_windows(output: FindSprayWindowsOutput) -> dict[str, Any]:
    """Janelas de um ponto."""
    return {
        "timezone": output.timezone,
        "evaluated_from": _moment(output.evaluated_from),
        "evaluated_until": _moment(output.evaluated_until),
        "rain_free_hours": output.rain_free_hours,
        "windows": [_window(window) for window in output.windows],
        "windows_omitted": output.windows_omitted,
        "discarded": [_discarded(period) for period in output.discarded],
    }


def field_spray_windows(output: FindFieldSprayWindowsOutput) -> dict[str, Any]:
    """Janelas por grupo de talhões que compartilham a previsão."""
    return {
        "groups": [
            {
                "fields": [_field(field) for field in group.fields],
                "total_area_ha": _number(group.total_area_ha),
                **spray_windows(group.windows),
            }
            for group in output.groups
        ]
    }


def fields(output: ListFieldsOutput) -> dict[str, Any]:
    """Talhões encontrados e a área somada."""
    return {
        "count": len(output.fields),
        "total_area_ha": _number(output.total_area_ha),
        "fields": [_field(field) for field in output.fields],
    }


def last_application(output: GetLastApplicationOutput) -> dict[str, Any]:
    """Talhão e última aplicação (null se nunca houve)."""
    record = output.last_application
    return {
        "field": _field(output.field),
        "last_application": None
        if record is None
        else {
            **_moment(record.applied_at),
            "product_name": record.product_name,
            "product_kind": record.product_kind.value,
            "days_since": record.days_since,
        },
    }


def method_recommendation(output: RecommendApplicationMethodOutput) -> dict[str, Any]:
    """Métodos do mais ao menos indicado, cada um com cultura, terreno, janelas e cobertura."""
    return {
        "field": _field(output.field),
        "timezone": output.timezone,
        "evaluated_from": _moment(output.evaluated_from),
        "evaluated_until": _moment(output.evaluated_until),
        "methods": [
            {"rank": rank, **_method(assessment)}
            for rank, assessment in enumerate(output.methods, start=1)
        ],
        "not_evaluated": list(output.not_evaluated),
    }


def _method(assessment: MethodAssessment) -> dict[str, Any]:
    coverage = assessment.coverage
    ground_issues = [
        {
            "date": day.isoformat(),
            "verdict": eligibility.verdict.value,
            "reasons": list(eligibility.reasons),
            "area_above_slope_limit_pct": eligibility.area_above_limit_pct,
        }
        for day, eligibility in assessment.ground_by_day
        if eligibility is not None and eligibility.verdict is not EligibilityVerdict.APT
    ]
    return {
        "method": assessment.method.value,
        "suitability": assessment.level.code,
        "crop_issue": assessment.crop_fit.code.value if assessment.crop_fit.code else None,
        "ground_issues": ground_issues,
        "windows": [
            {
                **_span(item.window.starts_at, item.window.ends_at),
                "suitability": item.level.code,
            }
            for item in assessment.windows[:WINDOWS_PER_METHOD]
        ],
        "windows_total": len(assessment.windows),
        "windows_lost_to_ground": assessment.windows_lost_to_ground,
        "coverage": {
            "capacity_ha_per_hour": coverage.capacity_ha_per_hour,
            "capacity_source": "reference",
            "hours_needed": coverage.hours_needed,
            "coverable_area_ha": coverage.coverable_area_ha,
            "covers_area": coverage.covers_area,
        },
    }


def error(code: str, detail: str, **extra: Any) -> dict[str, Any]:
    """Erro tratado: o prompt manda comunicar ao usuário, nunca seguir com dado inventado."""
    return {"error": code, "detail": detail, **extra}


def _field(field: Field) -> dict[str, Any]:
    return {
        "id": field.id,
        "name": field.name,
        "farm": field.farm_name,
        "crop": field.crop.name,
        "block": field.block,
        "variety": field.variety,
        "area_ha": _number(field.area_ha),
    }


def _window(window: SprayWindow) -> dict[str, Any]:
    return {
        **_span(window.starts_at, window.ends_at),
        "suitability": window.level.code,
        "duration_minutes": window.duration_minutes,
        "reasons": [_reason(reason) for reason in window.reasons],
        "mitigations": [mitigation.value for mitigation in window.mitigations],
    }


def _discarded(period: DiscardedPeriod) -> dict[str, Any]:
    return {
        **_span(period.starts_at, period.ends_at),
        "main_reason": _reason(period.dominant_reason),
        "other_reasons": [code.value for code in period.other_codes],
    }


def _reason(reason: Reason) -> dict[str, Any]:
    return {
        "code": reason.code.value,
        "measured": reason.measured,
        "limit": reason.limit,
        "unit": reason.unit,
        "at": reason.at.strftime("%H:%M"),
    }


def _span(starts_at: datetime, ends_at: datetime) -> dict[str, Any]:
    """Janelas e descartes não cruzam a meia-noite (ADR 0024): "end" 00:00 é o fim do dia."""
    return {
        "date": starts_at.date().isoformat(),
        "weekday": WEEKDAYS[starts_at.weekday()],
        "start": starts_at.strftime("%H:%M"),
        "end": ends_at.strftime("%H:%M"),
    }


def _moment(moment: datetime) -> dict[str, Any]:
    return {
        "date": moment.date().isoformat(),
        "weekday": WEEKDAYS[moment.weekday()],
        "time": moment.strftime("%H:%M"),
    }


def _number(value: Decimal) -> float:
    return float(value)
