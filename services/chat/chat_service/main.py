"""Bağımlılıkları birbirine bağlar ve FastAPI uygulamasını kurar."""

from codit_platform.health import health_router
from fastapi import FastAPI

app = FastAPI(title="chat")
app.include_router(health_router)
