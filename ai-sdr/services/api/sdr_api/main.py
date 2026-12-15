"""Ponto de entrada da API: `uvicorn sdr_api.main:create_app --factory`."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from sdr_api import health
from sdr_api.audit.router import router as audit_router
from sdr_api.core.config import Settings, get_settings
from sdr_api.core.logging import configure_logging
from sdr_api.core.middleware import RequestContextMiddleware
from sdr_api.core.resources import Resources
from sdr_api.operations.router import router as operations_router
from sdr_api.orgs.router import router as orgs_router
from sdr_api.scripts.router import router as scripts_router


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.resources = Resources.from_settings(settings)
        try:
            yield
        finally:
            await app.state.resources.close()

    app = FastAPI(
        title="AI SDR API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if settings.app_env != "production" else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router)
    app.include_router(orgs_router)
    app.include_router(operations_router)
    app.include_router(audit_router)
    app.include_router(scripts_router)
    return app
