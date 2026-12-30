"""Panelin mesaj sınırlarını okuduğu ve değiştirdiği uçlar: gerçek uygulama ve PostgreSQL ile."""

import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from codit_platform.auth import User, current_user
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.config import ChatApiSettings
from chat_service.main import create_app

pytestmark = pytest.mark.anyio

URL = "/v1/admin/chat/limits"
LOGS = "/v1/admin/chat/audit-logs"
ADMIN = uuid.uuid4()


@pytest.fixture
def app(settings: ChatApiSettings, engine: AsyncEngine) -> FastAPI:
    app = create_app(settings.model_copy(update={"answers_per_minute": 7}))
    _sign_in(app, "admin")
    return app


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app), base_url="http://chat") as client:
        yield client


def _sign_in(app: FastAPI, role: str) -> None:
    user = User(ADMIN, frozenset(), frozenset({role}), second_factor=True)
    app.dependency_overrides[current_user] = lambda: user


async def _logs(client: AsyncClient, topic: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = (await client.get(LOGS, params={"topic": topic})).json()["items"]
    return items


async def test_yonetici_sinirlari_okur_ve_misafirinkini_degistirir(client: AsyncClient) -> None:
    before = {"answers_per_minute": 7, "guest_max_characters": 4_000}
    after = before | {"guest_max_characters": 2_500}
    assert (await client.get(URL)).json() == before

    changed = await client.put(URL, json={"guest_max_characters": 2_500})

    assert (changed.status_code, changed.json()) == (200, after)
    assert (await client.get(URL)).json() == after


async def test_degisiklik_islem_gecmisine_yazilir_ayni_deger_yazilmaz(client: AsyncClient) -> None:
    for characters in (2_500, 2_500):
        await client.put(URL, json={"guest_max_characters": characters})

    (log,) = await _logs(client, "settings")
    assert (log["action"], log["actor_user_id"]) == ("guest_settings.updated", str(ADMIN))
    assert log["before"] == {"max_characters": 4_000}
    assert log["after"] == {"max_characters": 2_500}
    assert await _logs(client, "reports") == []


@pytest.mark.parametrize("characters", [499, 10_001, "4000", 4000.0, None])
async def test_sinir_disi_deger_422_alir(client: AsyncClient, characters: object) -> None:
    refused = await client.put(URL, json={"guest_max_characters": characters})

    assert refused.status_code == 422
    assert (await client.get(URL)).json()["guest_max_characters"] == 4_000


async def test_yonetici_olmayan_goremez_ve_degistiremez(app: FastAPI, client: AsyncClient) -> None:
    _sign_in(app, "moderator")

    assert (await client.get(URL)).status_code == 403
    assert (await client.put(URL, json={"guest_max_characters": 2_500})).status_code == 403
