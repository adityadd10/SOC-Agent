"""FastAPI application factory. Assembles every module's router
(docs/architecture/02-folder-structure.md §3) — as of M9, only the health router
exists; each later module that adds a router (per the endpoint outline in
docs/architecture/07-kafka-api-contract.md §4) registers it here via
`app.include_router(...)`, not by editing this file's structure.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from soc_platform.interfaces.api.envelope import register_error_envelope
from soc_platform.interfaces.api.routers import health, incidents, mitre
from soc_platform.interfaces.ws.alerts import router as alerts_ws_router
from soc_platform.platform_core.config import get_settings
from soc_platform.platform_core.container import build_container
from soc_platform.platform_core.db import engine
from soc_platform.platform_core.logging import configure_logging


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    configure_logging()
    app.state.container = build_container()
    yield
    await engine.dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )
    register_error_envelope(app)
    app.include_router(health.router)
    app.include_router(incidents.router)
    app.include_router(mitre.router)
    app.include_router(alerts_ws_router)
    return app


app = create_app()
