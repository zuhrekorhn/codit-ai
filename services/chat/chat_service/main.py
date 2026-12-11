"""Bağımlılıkları birbirine bağlar ve FastAPI uygulamasını kurar."""

from codit_platform.config import PlatformSettings
from codit_platform.health import health_router
from codit_platform.log import configure_logging
from codit_platform.telemetry import configure_telemetry
from fastapi import FastAPI

# chat'in kendine özgü ayarları (veritabanı adresi gibi) gelince burada
# PlatformSettings'ten türeyen bir ChatSettings sınıfı yazılacak.
settings = PlatformSettings()
configure_logging(service="chat", level=settings.log_level)

app = FastAPI(title="chat")
app.include_router(health_router)
configure_telemetry(app, service="chat", settings=settings)
