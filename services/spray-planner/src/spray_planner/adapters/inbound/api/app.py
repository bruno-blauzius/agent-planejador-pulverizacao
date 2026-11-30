"""Fábrica da aplicação FastAPI."""

from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from spray_planner.adapters.inbound.api.health import HealthCheck, create_health_router
from spray_planner.application.lifecycle import Lifecycle


def create_app(
    lifecycle: Lifecycle,
    liveness: HealthCheck,
    startup: HealthCheck,
    readiness: HealthCheck,
    routers: Sequence[APIRouter] = (),
    on_shutdown: Sequence[Callable[[], Awaitable[None]]] = (),
) -> FastAPI:
    """Monta a aplicação HTTP com as dependências recebidas da raiz de composição.

    `on_shutdown` fecha o que a raiz abriu (ex.: o cliente HTTP do Open-Meteo).
    """

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        lifecycle.mark_started()
        yield
        lifecycle.begin_shutdown()
        for close in on_shutdown:
            await close()

    app = FastAPI(title="spray-planner", docs_url="/docs", lifespan=lifespan)
    app.include_router(create_health_router(liveness, startup, readiness))
    for router in routers:
        app.include_router(router)
    return app
