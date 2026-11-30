"""Roda as avaliações do agente com LLM real sobre cenários de previsão reprodutíveis.

Uso (de services/spray-planner; custa chamadas ao modelo):
    uv run --env-file ../../.env python -m evals.run_evals            # experimento no LangSmith
    uv run --env-file ../../.env python -m evals.run_evals --local    # só placar no terminal

O agente é o mesmo da CLI (`build_agent` em main.py); só a previsão muda: cada caso usa
um cenário sintético com o relógio parado, para o mesmo pedido ter a mesma resposta
certa. Nunca altere um caso para o agente passar: aponte e pergunte (CLAUDE.md).
"""

import argparse
import asyncio
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langsmith import Client, aevaluate

from evals.evaluators import EVALUATORS, EvaluationResult, Evaluator
from spray_planner.config import Settings
from spray_planner.main import build_agent, build_agent_use_cases_for_scenario

DATASETS_DIR = Path(__file__).parent / "datasets"
LANGSMITH_DATASET_PREFIX = "spray-planner"


def load_cases(path: Path) -> list[dict[str, Any]]:
    """Casos do arquivo JSONL, um por linha."""
    with path.open(encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


async def run_agent(inputs: Mapping[str, Any]) -> dict[str, Any]:
    """Alvo da avaliação: pergunta ao agente no cenário do caso e devolve resposta e ferramentas."""
    settings = Settings()
    use_cases = build_agent_use_cases_for_scenario(settings, inputs["scenario"])
    agent = build_agent(settings, use_cases)
    state = await agent.ainvoke({"messages": [HumanMessage(content=inputs["question"])]})
    messages = state["messages"]
    tool_calls = [
        {"name": call["name"], "args": call["args"]}
        for message in messages
        if isinstance(message, AIMessage)
        for call in message.tool_calls
    ]
    return {"answer": str(messages[-1].text), "tool_calls": tool_calls}


def evaluate_case(
    outputs: Mapping[str, Any], reference: Mapping[str, Any]
) -> list[EvaluationResult]:
    """Aplica todos os avaliadores a uma saída."""
    return [evaluator(outputs, reference) for evaluator in EVALUATORS]


async def run_local(cases: Sequence[Mapping[str, Any]]) -> None:
    """Roda os casos em sequência e imprime o placar, sem enviar experimento ao LangSmith."""
    totals: dict[str, list[int]] = {}
    passed_cases = 0
    for case in cases:
        outputs = await run_agent(case["inputs"])
        results = [r for r in evaluate_case(outputs, case["reference"]) if r["score"] is not None]
        for result in results:
            totals.setdefault(result["key"], []).append(result["score"])
        passed = all(result["score"] == 1 for result in results)
        passed_cases += passed
        failures = [
            f"{r['key']} ({r.get('comment') or 'falhou'})" for r in results if r["score"] != 1
        ]
        print(
            f"{'OK ' if passed else 'ERR'} {case['id']}"
            + (f": {'; '.join(failures)}" if failures else "")
        )
        print(f"    ferramentas: {[call['name'] for call in outputs['tool_calls']]}")
        print(f"    resposta: {outputs['answer'][:300]!r}")

    print("\nPlacar por avaliador:")
    for key, scores in totals.items():
        print(f"  {key}: {sum(scores)}/{len(scores)}")
    print(f"Casos aprovados: {passed_cases}/{len(cases)}")


def _langsmith_evaluator(evaluator: Evaluator) -> Evaluator:
    """O LangSmith lê os nomes dos parâmetros; o comentário vazio não vai."""

    def wrapped(
        outputs: Mapping[str, Any], reference_outputs: Mapping[str, Any]
    ) -> EvaluationResult:
        result = evaluator(outputs, reference_outputs)
        return {key: value for key, value in result.items() if value is not None or key == "score"}

    wrapped.__name__ = evaluator.__name__
    return wrapped


def ensure_langsmith_dataset(client: Client, name: str, cases: Sequence[Mapping[str, Any]]) -> None:
    """Cria o dataset no LangSmith a partir do JSONL; se já existir, exige que seja igual.

    O arquivo versionado é a fonte da verdade. Mudou o arquivo, mude o nome do dataset
    (`--dataset-name`) em vez de editar o antigo, para os experimentos continuarem comparáveis.
    """
    if not client.has_dataset(dataset_name=name):
        dataset = client.create_dataset(name, description="Casos de avaliação do spray-planner")
        client.create_examples(
            dataset_id=dataset.id,
            examples=[
                {
                    "inputs": dict(case["inputs"]),
                    "outputs": dict(case["reference"]),
                    "metadata": {"case_id": case["id"], "notes": case.get("notes", "")},
                }
                for case in cases
            ],
        )
        return
    remote_ids = {
        example.metadata.get("case_id") if example.metadata else None
        for example in client.list_examples(dataset_name=name)
    }
    local_ids = {case["id"] for case in cases}
    if remote_ids != local_ids:
        raise SystemExit(
            f"O dataset {name!r} no LangSmith difere do arquivo local "
            f"(só no remoto: {sorted(map(str, remote_ids - local_ids))}; "
            f"só no local: {sorted(local_ids - remote_ids)}). Use outro --dataset-name."
        )


async def run_langsmith(
    cases: Sequence[Mapping[str, Any]], dataset_name: str, experiment_prefix: str
) -> None:
    """Sincroniza o dataset e roda o experimento no LangSmith."""
    client = Client()
    ensure_langsmith_dataset(client, dataset_name, cases)
    results = await aevaluate(
        run_agent,
        data=dataset_name,
        evaluators=[_langsmith_evaluator(evaluator) for evaluator in EVALUATORS],
        experiment_prefix=experiment_prefix,
        max_concurrency=2,
        client=client,
    )
    print(f"Experimento: {results.experiment_name}")


def main() -> None:
    """Lê os argumentos e roda no modo escolhido."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        action="append",
        help="arquivo JSONL dos casos; repita para vários (padrão: todos de evals/datasets)",
    )
    parser.add_argument(
        "--local", action="store_true", help="só placar no terminal, sem experimento no LangSmith"
    )
    parser.add_argument(
        "--dataset-name",
        help="nome no LangSmith, com um único --dataset (padrão: spray-planner-<arquivo>)",
    )
    parser.add_argument(
        "--experiment-prefix", default="spray-planner", help="prefixo do experimento no LangSmith"
    )
    args = parser.parse_args()

    paths: list[Path] = args.dataset or sorted(DATASETS_DIR.glob("*.jsonl"))
    if args.dataset_name and len(paths) != 1:
        parser.error("--dataset-name exige exatamente um --dataset")
    if args.local:
        asyncio.run(run_local([case for path in paths for case in load_cases(path)]))
        return
    for path in paths:
        dataset_name = args.dataset_name or f"{LANGSMITH_DATASET_PREFIX}-{path.stem}"
        asyncio.run(run_langsmith(load_cases(path), dataset_name, args.experiment_prefix))


if __name__ == "__main__":
    main()
