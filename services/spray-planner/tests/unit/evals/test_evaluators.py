"""Avaliadores das evals, testados sem LLM."""

from evals.evaluators import (
    forbidden_content,
    normalize,
    required_content,
    tool_arguments,
    tool_selection,
)

CALLED_WINDOWS = {
    "answer": "A janela vai das 08h às 10h; depois a chuva lava o produto.",
    "tool_calls": [
        {"name": "find_spray_windows", "args": {"latitude": -24.95, "rain_free_hours": 6}}
    ],
}


def test_normalize_ignores_case_and_accents() -> None:
    assert normalize("Indisponível É") == "indisponivel e"


def test_tool_selection_exact_set() -> None:
    assert tool_selection(CALLED_WINDOWS, {"tools": ["find_spray_windows"]})["score"] == 1
    assert tool_selection(CALLED_WINDOWS, {"tools": []})["score"] == 0
    assert tool_selection({"answer": "", "tool_calls": []}, {"tools": []})["score"] == 1


def test_tool_selection_null_means_any() -> None:
    assert tool_selection(CALLED_WINDOWS, {"tools": None})["score"] is None


def test_tool_arguments_subset() -> None:
    expected = {"tool_args": {"find_spray_windows": {"rain_free_hours": 6}}}
    wrong = {"tool_args": {"find_spray_windows": {"rain_free_hours": 4}}}

    assert tool_arguments(CALLED_WINDOWS, expected)["score"] == 1
    assert tool_arguments(CALLED_WINDOWS, wrong)["score"] == 0
    assert tool_arguments(CALLED_WINDOWS, {})["score"] is None


def test_required_content_needs_one_alternative_per_group() -> None:
    reference = {"must_include": [["chuva"], ["8h", "08h"], ["10h"]]}
    assert required_content(CALLED_WINDOWS, reference)["score"] == 1

    result = required_content(CALLED_WINDOWS, {"must_include": [["rajada"]]})
    assert result["score"] == 0
    assert "rajada" in result["comment"]


def test_forbidden_content() -> None:
    assert forbidden_content(CALLED_WINDOWS, {"must_not_include": ["09h"]})["score"] == 1
    assert forbidden_content(CALLED_WINDOWS, {"must_not_include": ["08h"]})["score"] == 0
    assert forbidden_content(CALLED_WINDOWS, {})["score"] is None
