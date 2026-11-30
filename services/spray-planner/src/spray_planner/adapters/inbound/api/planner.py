"""Rota interna da conversa do Planejador, chamada só pela API Go (ADR 0026).

Valida o corpo (retrato dos talhões no formato do `openapi.yaml`), converte para o
domínio, chama a conversa e serializa a resposta. Erros honestos: previsão indisponível
e agente indisponível respondem 502 com o código que a API repassa ao front.
"""

import hmac
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import AwareDatetime, BaseModel, Field, SecretStr

from spray_planner.adapters.inbound.agent.conversation import (
    AgentUnavailableError,
    PlannerConversation,
)
from spray_planner.adapters.outbound.fields.snapshot import RequestFieldSnapshot
from spray_planner.application.errors import WeatherUnavailableError
from spray_planner.domain.entities.field import ApplicationRecord, ProductKind
from spray_planner.domain.entities.field import CropRef as DomainCropRef
from spray_planner.domain.entities.field import Field as DomainField
from spray_planner.domain.value_objects.coordinates import Coordinates
from spray_planner.domain.value_objects.spray_method import (
    EligibilityVerdict,
    GroundDay,
    MethodEligibility,
    SprayMethod,
)

MAX_FIELDS = 50


class CropSchema(BaseModel):
    code: str = Field(min_length=1)
    name: str = Field(min_length=1)


class LastApplicationSchema(BaseModel):
    applied_at: AwareDatetime
    product_name: str = Field(min_length=1)
    product_kind: ProductKind


class MethodEligibilitySchema(BaseModel):
    method: SprayMethod
    verdict: EligibilityVerdict
    reasons: list[str] = []
    area_above_limit_pct: float | None = None


class TrafficabilityDaySchema(BaseModel):
    date: date
    soil_state: str
    methods: list[MethodEligibilitySchema]


class FieldSnapshotSchema(BaseModel):
    """Talhão como a API o vê, mais o ponto para a previsão e o veredito do terreno."""

    id: str = Field(min_length=1)
    farm_id: str = Field(min_length=1)
    farm_name: str = Field(min_length=1)
    name: str = Field(min_length=1)
    block: str | None = None
    variety: str | None = None
    crop: CropSchema
    area_ha: Decimal = Field(gt=0)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    last_application: LastApplicationSchema | None = None
    trafficability: list[TrafficabilityDaySchema] = []


class ConversationMessageRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=2000)
    product_kind: ProductKind | None = None
    fields: list[FieldSnapshotSchema] = Field(min_length=1, max_length=MAX_FIELDS)


class ConsultedSourceSchema(BaseModel):
    kind: Literal["weather", "conditions", "product_rules", "operational_capacity"]
    title: str
    detail: str


class AgentMessageSchema(BaseModel):
    text: str


class ConversationMessageResponse(BaseModel):
    message: AgentMessageSchema
    consulted: list[ConsultedSourceSchema]


class AgentErrorSchema(BaseModel):
    code: Literal["weather_unavailable", "agent_unavailable"]
    detail: str


def create_planner_router(conversation: PlannerConversation, token: SecretStr) -> APIRouter:
    """Rota da conversa, protegida pelo segredo compartilhado com a API."""

    def require_token(authorization: Annotated[str | None, Header()] = None) -> None:
        expected = f"Bearer {token.get_secret_value()}"
        if authorization is None or not hmac.compare_digest(authorization, expected):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid internal token")

    router = APIRouter(prefix="/v1", tags=["planner"], dependencies=[Depends(require_token)])

    @router.post(
        "/conversations/{conversation_id}/messages",
        response_model=ConversationMessageResponse,
        responses={502: {"model": AgentErrorSchema, "description": "Previsão ou agente fora."}},
    )
    async def send_message(
        conversation_id: str, request: ConversationMessageRequest
    ) -> ConversationMessageResponse | JSONResponse:
        try:
            reply = await conversation.reply(
                thread_id=f"{request.user_id}:{conversation_id}",
                text=request.text,
                snapshot=_snapshot(request.fields),
                product_kind=request.product_kind,
            )
        except WeatherUnavailableError:
            return _agent_error("weather_unavailable", "weather forecast unavailable")
        except AgentUnavailableError:
            return _agent_error("agent_unavailable", "planner agent unavailable")
        return ConversationMessageResponse(
            message=AgentMessageSchema(text=reply.text),
            consulted=[
                ConsultedSourceSchema.model_validate(source, from_attributes=True)
                for source in reply.consulted
            ],
        )

    return router


def _agent_error(
    code: Literal["weather_unavailable", "agent_unavailable"], detail: str
) -> JSONResponse:
    body = AgentErrorSchema(code=code, detail=detail)
    return JSONResponse(status_code=status.HTTP_502_BAD_GATEWAY, content=body.model_dump())


def _snapshot(fields: list[FieldSnapshotSchema]) -> RequestFieldSnapshot:
    return RequestFieldSnapshot(
        fields=[_field(item) for item in fields],
        last_applications={
            item.id: _application(item.id, item.last_application)
            for item in fields
            if item.last_application is not None
        },
        ground={item.id: [_ground_day(day) for day in item.trafficability] for item in fields},
    )


def _field(item: FieldSnapshotSchema) -> DomainField:
    return DomainField(
        id=item.id,
        farm_id=item.farm_id,
        farm_name=item.farm_name,
        name=item.name,
        block=item.block,
        variety=item.variety,
        crop=DomainCropRef(code=item.crop.code, name=item.crop.name),
        area_ha=item.area_ha,
        location=Coordinates(item.latitude, item.longitude),
    )


def _application(field_id: str, item: LastApplicationSchema) -> ApplicationRecord:
    applied_at: datetime = item.applied_at
    return ApplicationRecord(
        field_id=field_id,
        applied_at=applied_at,
        product_name=item.product_name,
        product_kind=item.product_kind,
    )


def _ground_day(item: TrafficabilityDaySchema) -> GroundDay:
    return GroundDay(
        day=item.date,
        soil_state=item.soil_state,
        methods=tuple(
            MethodEligibility(
                method=entry.method,
                verdict=entry.verdict,
                reasons=tuple(entry.reasons),
                area_above_limit_pct=entry.area_above_limit_pct,
            )
            for entry in item.methods
        ),
    )
