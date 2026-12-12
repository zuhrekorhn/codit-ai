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

from account_service.adapters.profiles import SqlProfileRepository
from account_service.api.me import me_router
from account_service.application.get_profile import GetProfile
from account_service.application.open_profile import OpenProfile
from account_service.config import AccountApiSettings


def create_app(settings: AccountApiSettings) -> FastAPI:
    """Uygulamayı verilen ayarlarla kurar. Veritabanına ve Keycloak'a ilk istekte bağlanır."""
    engine = create_engine(settings.database_url.get_secret_value())
    keycloak = ServiceClient("keycloak", str(settings.keycloak_url))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await keycloak.aclose()
        await engine.dispose()

    app = FastAPI(title="account", lifespan=lifespan)
    profiles = SqlProfileRepository(engine)
    app.include_router(health_router)
    app.include_router(me_router(OpenProfile(profiles), GetProfile(profiles)))
    add_problem_handlers(app)
    add_auth(app, TokenVerifier(keycloak, issuer=settings.keycloak_issuer))
    return app


def app_from_env() -> FastAPI:
    """uvicorn'un çağırdığı fonksiyon (--factory): ayarları ortamdan okur, log ve izlemeyi kurar."""
    settings = AccountApiSettings()
    configure_logging(service="account", level=settings.log_level)
    app = create_app(settings)
    configure_telemetry(app, service="account", settings=settings)
    return app
