"""Bağımlılıkları birbirine bağlar ve FastAPI uygulamasını kurar."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
from codit_platform.auth import TokenVerifier, add_auth
from codit_platform.db import create_engine
from codit_platform.health import health_router
from codit_platform.http_client import ServiceClient
from codit_platform.log import configure_logging
from codit_platform.problems import add_problem_handlers
from codit_platform.telemetry import configure_telemetry
from fastapi import FastAPI

from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.env_master_key import EnvMasterKey
from chat_service.adapters.messages import SqlMessageReader
from chat_service.api.messages import messages_router
from chat_service.application.read_messages import ReadMessages
from chat_service.config import ChatApiSettings


def create_app(
    settings: ChatApiSettings, *, transport: httpx2.AsyncBaseTransport | None = None
) -> FastAPI:
    """Uygulamayı verilen ayarlarla kurar.

    Açılırken veritabanına bağlanır: şifreleme anahtarları açılamazsa servis de açılmaz.
    transport yalnızca testlerde verilir, Keycloak'ın yerine geçer.
    """
    engine = create_engine(settings.database_url.get_secret_value())
    cipher = DataKeyCipher(engine, EnvMasterKey(settings.master_keys))
    keycloak = ServiceClient("keycloak", str(settings.keycloak_url), transport=transport)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            await cipher.load()
            yield
        finally:
            await keycloak.aclose()
            await engine.dispose()

    app = FastAPI(title="chat", lifespan=lifespan)
    app.include_router(health_router)
    app.include_router(messages_router(ReadMessages(SqlMessageReader(engine, cipher))))
    add_problem_handlers(app)
    add_auth(app, TokenVerifier(keycloak, issuer=settings.keycloak_issuer))
    return app


def app_from_env() -> FastAPI:
    """uvicorn'un çağırdığı fonksiyon (--factory): ayarları ortamdan okur, log ve izlemeyi kurar."""
    settings = ChatApiSettings()
    configure_logging(service="chat", level=settings.log_level)
    app = create_app(settings)
    configure_telemetry(app, service="chat", settings=settings)
    return app
