"""Panelin mesaj sınırını okuduğu uç."""

import uuid

import pytest
from codit_platform.auth import User, current_user
from httpx2 import ASGITransport, AsyncClient

from chat_service.config import ChatApiSettings
from chat_service.main import create_app

pytestmark = pytest.mark.anyio


@pytest.mark.parametrize(("role", "status"), [("admin", 200), ("moderator", 403)])
async def test_mesaj_sinirini_yalnizca_yonetici_okur(
    settings: ChatApiSettings, role: str, status: int
) -> None:
    app = create_app(settings.model_copy(update={"answers_per_minute": 7}))
    app.dependency_overrides[current_user] = lambda: User(
        uuid.uuid4(), frozenset(), frozenset({role})
    )
    async with AsyncClient(transport=ASGITransport(app), base_url="http://chat") as client:
        response = await client.get("/v1/admin/chat/limits")

    assert response.status_code == status
    if status == 200:
        assert response.json() == {"answers_per_minute": 7}
