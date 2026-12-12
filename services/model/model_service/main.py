"""Bağımlılıkları birbirine bağlar ve FastAPI uygulamasını kurar."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from codit_platform.auth import TokenVerifier, add_auth
from codit_platform.db import create_engine
from codit_platform.health import health_router
from codit_platform.http_client import ServiceClient
from codit_platform.log import configure_logging
from codit_platform.problems import add_problem_handlers
from codit_platform.telemetry import configure_telemetry
from fastapi import FastAPI

from model_service.adapters.catalog import SqlCatalog
from model_service.api.completions import completions_router
from model_service.application.estimate_completion import EstimateCompletion
from model_service.config import ModelApiSettings


def create_app(settings: ModelApiSettings) -> FastAPI:
    """Uygulamayı verilen ayarlarla kurar. Veritabanına ve Keycloak'a ilk istekte bağlanır."""
    engine = create_engine(settings.database_url.get_secret_value())
    keycloak = ServiceClient("keycloak", str(settings.keycloak_url))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await keycloak.aclose()
        await engine.dispose()

    app = FastAPI(title="model", lifespan=lifespan)
    app.include_router(health_router)
    app.include_router(completions_router(EstimateCompletion(SqlCatalog(engine))))
    add_problem_handlers(app)
    add_auth(app, TokenVerifier(keycloak, issuer=settings.keycloak_issuer))
    return app


def app_from_env() -> FastAPI:
    """uvicorn'un çağırdığı fonksiyon (--factory): ayarları ortamdan okur, log ve izlemeyi kurar."""
    settings = ModelApiSettings()
    configure_logging(service="model", level=settings.log_level)
    app = create_app(settings)
    configure_telemetry(app, service="model", settings=settings)
    return app
