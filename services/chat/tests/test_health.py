"""Uygulamanın açılışı ve ortak hata biçimi."""

import pytest
from httpx2 import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.config import ChatApiSettings
from chat_service.main import create_app
from chat_service.ports.master_key import MasterKeyError

pytestmark = pytest.mark.anyio


async def test_health_ayakta_oldugunu_soyler(settings: ChatApiSettings) -> None:
    async with AsyncClient(
        transport=ASGITransport(create_app(settings)), base_url="http://chat"
    ) as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_olmayan_adres_ortak_hata_bicimiyle_doner(settings: ChatApiSettings) -> None:
    async with AsyncClient(
        transport=ASGITransport(create_app(settings)), base_url="http://chat"
    ) as client:
        response = await client.get("/yok")

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "not_found"


async def test_veri_anahtari_acilamazsa_servis_acilmaz(
    settings: ChatApiSettings, engine: AsyncEngine
) -> None:
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        pass

    other = SecretStr("mk1=" + "A" * 43 + "=")
    broken = create_app(settings.model_copy(update={"master_keys": other}))
    with pytest.raises(MasterKeyError):
        async with broken.router.lifespan_context(broken):
            pass
