"""Bağımlılıkları birbirine bağlar ve FastAPI uygulamasını kurar."""

from codit_platform.config import PlatformSettings
from codit_platform.health import health_router
from codit_platform.log import configure_logging
from codit_platform.problems import add_problem_handlers
from codit_platform.telemetry import configure_telemetry
from fastapi import FastAPI

# Veritabanına bağlanan ilk uç gelince burada AccountSettings kullanılacak.
settings = PlatformSettings()
configure_logging(service="account", level=settings.log_level)

app = FastAPI(title="account")
app.include_router(health_router)
add_problem_handlers(app)
configure_telemetry(app, service="account", settings=settings)
