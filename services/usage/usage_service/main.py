"""Bağımlılıkları birbirine bağlar ve FastAPI uygulamasını kurar."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from codit_platform.db import create_engine
from codit_platform.health import health_router
from codit_platform.log import configure_logging
from codit_platform.problems import add_problem_handlers
from codit_platform.ready import ready_router
from codit_platform.telemetry import configure_telemetry
from fastapi import FastAPI

from usage_service.config import UsageSettings


def create_app(settings: UsageSettings) -> FastAPI:
    """Uygulamayı verilen ayarlarla kurar. Veritabanına ilk istekte bağlanır."""
    engine = create_engine(settings.database_url.get_secret_value())

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await engine.dispose()

    app = FastAPI(title="usage", lifespan=lifespan)
    app.include_router(health_router)
    app.include_router(ready_router(engine))
    add_problem_handlers(app)
    return app


def app_from_env() -> FastAPI:
    """uvicorn'un çağırdığı fonksiyon (--factory): ayarları ortamdan okur, log ve izlemeyi kurar."""
    settings = UsageSettings()
    configure_logging(service="usage", level=settings.log_level)
    app = create_app(settings)
    configure_telemetry(app, service="usage", settings=settings)
    return app
