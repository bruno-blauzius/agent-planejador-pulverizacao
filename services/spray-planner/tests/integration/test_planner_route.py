"""Rota interna da conversa (ADR 0026) com modelo roteirizado e previsão sintética (sem rede)."""

from collections.abc import Iterator
from typing import Any

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import SecretStr

from spray_planner.adapters.inbound.agent.conversation import PlannerConversation
from spray_planner.adapters.inbound.agent.graph import render_screen_context
from spray_planner.adapters.inbound.api.app import create_app
from spray_planner.adapters.inbound.api.planner import create_planner_router
from spray_planner.adapters.outbound.clock import FixedClock
from spray_planner.adapters.outbound.weather.scenarios import SCENARIO_NOW, ScenarioForecastReader
from spray_planner.application.lifecycle import Lifecycle
from spray_planner.application.use_cases.check_liveness import CheckLiveness
from spray_planner.application.use_cases.check_readiness import CheckReadiness
from spray_planner.application.use_cases.check_startup import CheckStartup
from spray_planner.config import Settings
from spray_planner.domain.entities.field import ProductKind
from spray_planner.main import build_planner_agent_factory
from tests.integration.test_agent_graph import ToolCallingFakeModel

TOKEN = "segredo-de-teste"
AUTH = {"Authorization": f"Bearer {TOKEN}"}

T3: dict[str, Any] = {
    "id": "8a1c0e5e-0000-4000-8000-000000000003",
    "farm_id": "farm-1",
    "farm_name": "Fazenda Santa Rita",
    "name": "T3",
    "block": "Sul",
    "variety": None,
    "crop": {"code": "soybean", "name": "Soja"},
    "area_ha": "55.0",
    "latitude": -24.953,
    "longitude": -53.453,
    "last_application": None,
    "trafficability": [
        {
            "date": "2026-12-01",
            "soil_state": "waterlogged",
            "methods": [
                {"method": "tractor_boom", "verdict": "unfit", "reasons": ["soil_waterlogged"]},
                {"method": "drone", "verdict": "apt", "reasons": []},
            ],
        }
    ],
}


class RecordingModel(ToolCallingFakeModel):
    """Modelo roteirizado que guarda as mensagens recebidas (para ver o prompt)."""

    seen: list[Any] = []

    def _generate(self, messages: Any, *args: Any, **kwargs: Any) -> Any:
        self.seen.append(messages)
        return super()._generate(messages, *args, **kwargs)


def client_with(
    *replies: AIMessage, scenario: str = "ideal_week"
) -> tuple[TestClient, RecordingModel]:
    script: Iterator[AIMessage] = iter(replies)
    model = RecordingModel(messages=script, seen=[])
    factory = build_planner_agent_factory(
        Settings(),
        ScenarioForecastReader(scenario),
        FixedClock(SCENARIO_NOW),
        model,
        InMemorySaver(),
    )
    lifecycle = Lifecycle()
    app = create_app(
        lifecycle=lifecycle,
        liveness=CheckLiveness(),
        startup=CheckStartup(lifecycle),
        readiness=CheckReadiness(lifecycle, ()),
        routers=[create_planner_router(PlannerConversation(factory), SecretStr(TOKEN))],
    )
    return TestClient(app), model


def body(text: str = "Qual equipamento uso no T3?") -> dict[str, Any]:
    return {"user_id": "user-1", "text": text, "product_kind": "fungicide", "fields": [T3]}


def recommend_call() -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[
            {
                "name": "recommend_application_method",
                "args": {"field_id": T3["id"], "days": 2},
                "id": "call-1",
            }
        ],
    )


def test_rejects_requests_without_the_shared_token() -> None:
    client, _ = client_with(AIMessage(content="oi"))

    assert client.post("/v1/conversations/c1/messages", json=body()).status_code == 401
    wrong = {"Authorization": "Bearer outro"}
    assert (
        client.post("/v1/conversations/c1/messages", json=body(), headers=wrong).status_code == 401
    )


def test_answers_with_text_and_the_sources_the_tools_used() -> None:
    client, _ = client_with(
        recommend_call(), AIMessage(content="Use o drone: o solo está encharcado.")
    )

    response = client.post("/v1/conversations/c1/messages", json=body(), headers=AUTH)

    assert response.status_code == 200
    payload = response.json()
    assert payload["message"]["text"] == "Use o drone: o solo está encharcado."
    kinds = [source["kind"] for source in payload["consulted"]]
    assert kinds == ["weather", "conditions", "conditions", "operational_capacity"]


def test_answer_without_tools_consults_nothing() -> None:
    client, _ = client_with(AIMessage(content="Dose é com o agrônomo e a bula."))

    response = client.post("/v1/conversations/c1/messages", json=body("Qual dose?"), headers=AUTH)

    assert response.json()["consulted"] == []


def test_prompt_carries_the_selected_fields_and_product() -> None:
    client, model = client_with(AIMessage(content="ok"))

    client.post("/v1/conversations/c1/messages", json=body(), headers=AUTH)

    system_prompt = str(model.seen[0][0].content)
    assert f"T3 (id `{T3['id']}`), Soja, 55 ha, Fazenda Santa Rita" in system_prompt
    assert "fungicida" in system_prompt


def test_conversation_remembers_previous_messages_per_user() -> None:
    client, model = client_with(AIMessage(content="primeira"), AIMessage(content="segunda"))

    client.post("/v1/conversations/c1/messages", json=body("um"), headers=AUTH)
    client.post("/v1/conversations/c1/messages", json=body("dois"), headers=AUTH)

    assert len(model.seen[1]) > len(model.seen[0])  # a segunda rodada inclui a primeira


def test_weather_outage_is_an_honest_502() -> None:
    client, _ = client_with(
        recommend_call(), AIMessage(content="A previsão está fora do ar."), scenario="weather_down"
    )

    response = client.post("/v1/conversations/c1/messages", json=body(), headers=AUTH)

    assert response.status_code == 502
    assert response.json()["code"] == "weather_unavailable"


def test_model_failure_is_agent_unavailable() -> None:
    client, _ = client_with()  # roteiro vazio: o modelo falha na primeira chamada

    response = client.post("/v1/conversations/c1/messages", json=body(), headers=AUTH)

    assert response.status_code == 502
    assert response.json()["code"] == "agent_unavailable"


def test_invalid_snapshot_is_rejected() -> None:
    client, _ = client_with(AIMessage(content="ok"))
    no_fields = {**body(), "fields": []}

    response = client.post("/v1/conversations/c1/messages", json=no_fields, headers=AUTH)

    assert response.status_code == 422


def test_screen_context_without_product() -> None:
    from tests.builders import make_field

    text = render_screen_context([make_field("t1", "T1", area_ha="100")], None)

    assert "T1 (id `t1`)" in text
    assert "100 ha" in text
    assert "não informado" in text
    assert ProductKind.FUNGICIDE.value not in text


def test_blank_internal_token_disables_the_route() -> None:
    assert Settings(internal_token="").internal_token is None
    assert Settings(internal_token="  ").internal_token is None
