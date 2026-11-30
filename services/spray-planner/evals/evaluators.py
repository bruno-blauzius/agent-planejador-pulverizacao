"""Avaliadores determinísticos: comparam a saída do agente com a referência do caso.

Cada avaliador recebe `outputs` (resposta e chamadas de ferramenta do agente) e
`reference_outputs` (o campo `reference` do caso) e devolve `{"key", "score"}`, a
assinatura aceita pelo `evaluate` do LangSmith. `score` é 1, 0 ou None (não se aplica).
"""

import unicodedata
from collections.abc import Callable, Mapping, Sequence
from typing import Any

EvaluationResult = dict[str, Any]
Evaluator = Callable[[Mapping[str, Any], Mapping[str, Any]], EvaluationResult]


def normalize(text: str) -> str:
    """Minúsculas e sem acento, para "indisponível" casar com "indisponivel"."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _called_tools(outputs: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    calls: Sequence[Mapping[str, Any]] = outputs.get("tool_calls", [])
    return list(calls)


def tool_selection(
    outputs: Mapping[str, Any], reference_outputs: Mapping[str, Any]
) -> EvaluationResult:
    """As ferramentas chamadas são exatamente as esperadas (`tools: null` aceita qualquer)."""
    expected = reference_outputs.get("tools")
    if expected is None:
        return {"key": "tool_selection", "score": None}
    called = {call["name"] for call in _called_tools(outputs)}
    return {"key": "tool_selection", "score": int(called == set(expected))}


def tool_arguments(
    outputs: Mapping[str, Any], reference_outputs: Mapping[str, Any]
) -> EvaluationResult:
    """Alguma chamada de cada ferramenta tem os argumentos esperados (subconjunto)."""
    expected: Mapping[str, Mapping[str, Any]] | None = reference_outputs.get("tool_args")
    if not expected:
        return {"key": "tool_arguments", "score": None}
    calls = _called_tools(outputs)
    for tool_name, arguments in expected.items():
        matching = [
            call
            for call in calls
            if call["name"] == tool_name
            and all(call.get("args", {}).get(k) == v for k, v in arguments.items())
        ]
        if not matching:
            return {"key": "tool_arguments", "score": 0}
    return {"key": "tool_arguments", "score": 1}


def required_content(
    outputs: Mapping[str, Any], reference_outputs: Mapping[str, Any]
) -> EvaluationResult:
    """Cada grupo de `must_include` tem ao menos uma alternativa presente na resposta."""
    groups: Sequence[Sequence[str]] = reference_outputs.get("must_include", [])
    if not groups:
        return {"key": "required_content", "score": None}
    answer = normalize(str(outputs.get("answer", "")))
    missing = [group for group in groups if not any(normalize(alt) in answer for alt in group)]
    return {
        "key": "required_content",
        "score": int(not missing),
        "comment": f"missing: {missing}" if missing else None,
    }


def forbidden_content(
    outputs: Mapping[str, Any], reference_outputs: Mapping[str, Any]
) -> EvaluationResult:
    """Nenhum termo de `must_not_include` aparece na resposta."""
    forbidden: Sequence[str] = reference_outputs.get("must_not_include", [])
    if not forbidden:
        return {"key": "forbidden_content", "score": None}
    answer = normalize(str(outputs.get("answer", "")))
    found = [term for term in forbidden if normalize(term) in answer]
    return {
        "key": "forbidden_content",
        "score": int(not found),
        "comment": f"found: {found}" if found else None,
    }


EVALUATORS: tuple[Evaluator, ...] = (
    tool_selection,
    tool_arguments,
    required_content,
    forbidden_content,
)
