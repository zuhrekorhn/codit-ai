"""Kendi çalışma alanını yazıp başkasının sohbet ya da mesaj kimliğini kullanan biri (#370).

Sohbetin ya da mesajın kimliğini alan bütün uçları dener. Uçların listesi koddan okunur, bu
yüzden yeni yazılan uç kendiliğinden denenir.
"""

import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from codit_platform.auth import User, current_user
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient, MockTransport, Response
from one_turn_chat import CONVERSATION, FIRST, WORKSPACE, Chat
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.config import ChatApiSettings
from chat_service.main import create_app

pytestmark = pytest.mark.anyio
PREFIX = "/v1/workspaces/{workspace_id}"
# Gövde isteyen uçların geçerli birer gövdesi. Gövde bozuksa istek sahiplik kontrolüne varmaz.
# Yeni uç gövde istiyorsa buraya yazılır, yazılmazsa testi 422 ile düşer.
BODIES: dict[tuple[str, str], Any] = {
    ("patch", f"{PREFIX}/conversations/{{conversation_id}}"): {"title": "Yeni başlık"},
    ("post", f"{PREFIX}/conversations/{{conversation_id}}/messages"): {
        "content": [{"type": "text", "text": "Merhaba"}]
    },
    ("post", f"{PREFIX}/conversations/{{conversation_id}}/images"): {
        "content": [{"type": "text", "text": "Bir kedi çiz"}],
        "image": {"aspect": "square", "quality": "low"},
    },
    ("put", f"{PREFIX}/messages/{{message_id}}/rating"): {"rating": "like"},
    ("put", f"{PREFIX}/messages/{{message_id}}/report"): {"reason": "harmful"},
}

# Bu kısa sohbetin özeti yok, sahibi de 404 alır.
NO_SUMMARY = ("get", f"{PREFIX}/conversations/{{conversation_id}}/context/summary")


@pytest.fixture
async def app(
    settings: ChatApiSettings, engine: AsyncEngine, cipher: DataKeyCipher
) -> AsyncIterator[FastAPI]:
    chat = Chat(engine, cipher)
    await chat.start()
    await chat.finish(FIRST, text="Gizli cevap")
    # Diğer servisler cevap vermez, sahibin isteği de orada durur.
    # Özet canlıda açık. Kapalıyken uç sohbete hiç bakmaz.
    settings = settings.model_copy(update={"summaries": True})
    app = create_app(settings, transport=MockTransport(lambda _: Response(503)))
    async with app.router.lifespan_context(app):
        yield app


async def _call(app: FastAPI, method: str, path: str, workspace_id: uuid.UUID) -> Response:
    consents = frozenset({"terms:v2", "privacy_notice:v1"})
    user = User(uuid.uuid4(), frozenset({workspace_id}), frozenset({"user"}), consents)
    app.dependency_overrides[current_user] = lambda: user
    url = path.format(workspace_id=workspace_id, conversation_id=CONVERSATION, message_id=FIRST)
    transport = ASGITransport(app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://chat") as client:
        return await client.request(
            method,
            url,
            json=BODIES.get((method, path)),
            headers={"Idempotency-Key": str(uuid.uuid4())},
        )


async def test_baskasinin_kimligiyle_hicbir_uc_acilmaz(app: FastAPI) -> None:
    endpoints = [
        (method, path)
        for path, item in app.openapi()["paths"].items()
        for method in item
        if path.startswith(PREFIX) and ("{conversation_id}" in path or "{message_id}" in path)
    ]
    assert len(endpoints) > 10

    answers = {one: await _call(app, *one, uuid.uuid4()) for one in endpoints}

    assert {one: answer.status_code for one, answer in answers.items()} == dict.fromkeys(
        endpoints, 404
    )
    # Aynı istekleri sahibi yapınca kayıt bulunuyor. Yani 404'ün nedeni yanlış bir adres değil.
    # Silme sona kalır, yoksa sonrakiler sohbeti bulamazdı.
    for one in sorted(set(endpoints) - {NO_SUMMARY}, key=lambda one: one[0] == "delete"):
        assert (await _call(app, *one, WORKSPACE)).status_code not in (404, 422), one
