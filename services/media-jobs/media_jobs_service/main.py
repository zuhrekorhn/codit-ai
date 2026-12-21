"""Bağımlılıkları birbirine bağlar ve FastAPI uygulamasını kurar."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from codit_platform.auth import TokenVerifier, add_auth
from codit_platform.db import create_engine
from codit_platform.health import health_router
from codit_platform.http_client import ServiceClient
from codit_platform.log import configure_logging
from codit_platform.problems import add_problem_handlers
from codit_platform.ready import ready_router
from codit_platform.telemetry import configure_telemetry
from fastapi import FastAPI

from media_jobs_service.config import MediaJobsApiSettings


def create_app(settings: MediaJobsApiSettings) -> FastAPI:
    """Uygulamayı verilen ayarlarla kurar. Veritabanına ilk istekte bağlanır.

    Uçlar #353'ün sonraki parçalarında eklenecek. /ready yalnızca veritabanını yoklar, depo düşünce
    bütün uçlar kapanmasın diye depoya bakmaz.
    """
    engine = create_engine(settings.database_url.get_secret_value())
    keycloak = ServiceClient("keycloak", str(settings.keycloak_url))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await keycloak.aclose()
        await engine.dispose()

    app = FastAPI(title="media-jobs", lifespan=lifespan)
    app.include_router(health_router)
    app.include_router(ready_router(engine))
    add_problem_handlers(app)
    add_auth(app, TokenVerifier(keycloak, issuer=settings.keycloak_issuer))
    return app


def app_from_env() -> FastAPI:
    """uvicorn'un çağırdığı fonksiyon (--factory): ayarları ortamdan okur, log ve izlemeyi kurar."""
    settings = MediaJobsApiSettings()
    configure_logging(service="media-jobs", level=settings.log_level)
    app = create_app(settings)
    configure_telemetry(app, service="media-jobs", settings=settings)
    return app
