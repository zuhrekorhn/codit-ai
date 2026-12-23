"""Doluluk, özet ve "Topla" uçları. Veritabanı gerçek, diğer servisler sahte."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest
from chat_contract import assert_matches
from codit_platform.auth import User, current_user
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient, Response
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.answers import SqlAnswerRepository
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.config import ChatApiSettings
from chat_service.domain.completion import AnswerDone
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ModelPreference,
    NewConversation,
    NewTurn,
    RequestKey,
    Selection,
)
from chat_service.domain.owner import Member
from chat_service.main import create_app

pytestmark = pytest.mark.anyio
WORKSPACE, MODEL = uuid.uuid4(), uuid.uuid4()
OWNER = Member(WORKSPACE, uuid.uuid4())
DONE = AnswerDone(MODEL, None, "stop", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840, "v1")
CONSENTS = frozenset({"terms:v2", "privacy_notice:v1"})


class Services:
    """Keycloak, billing ve model. gate işaretlenene kadar özet gelmez."""

    def __init__(self) -> None:
        self.asked: list[dict[str, Any]] = []
        self.gate = asyncio.Event()
        self.status = 200
        self.is_day_full = False

    async def __call__(self, request: httpx2.Request) -> Response:
        if request.url.path == "/internal/spending-limits/today":
            return Response(
                200, json={"is_total_full": self.is_day_full, "is_free_full": self.is_day_full}
            )
        if request.url.path != "/internal/completions/summarize":
            return Response(200, json={"access_token": "servis-token", "expires_in": 300})
        self.asked.append(json.loads(request.content))
        number = len(self.asked)
        await self.gate.wait()
        return Response(self.status, json={"summary": f"Özet {number}"})


@pytest.fixture
def services() -> Services:
    return Services()


@pytest.fixture
def is_enabled() -> bool:
    return True


@pytest.fixture
def app(settings: ChatApiSettings, services: Services, is_enabled: bool) -> FastAPI:
    settings = settings.model_copy(update={"summaries": is_enabled, "answers_per_minute": 2})
    app = create_app(settings, transport=httpx2.MockTransport(services))
    # Dakikalık sınır kişiye sayılır, her test yeni bir kişiyle başlar.
    user_id = uuid.uuid4()
    app.dependency_overrides[current_user] = lambda: User(
        user_id, frozenset({WORKSPACE}), frozenset(), CONSENTS
    )
    return app


@pytest.fixture
async def client(app: FastAPI, engine: AsyncEngine) -> AsyncIterator[AsyncClient]:
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://chat") as client,
    ):
        yield client


async def _chat(engine: AsyncEngine, cipher: DataKeyCipher, turns: int = 4) -> str:
    """Her sırası 40 KB olan sohbetin context adresi."""
    conversations, answers = (
        SqlConversationRepository(engine, cipher),
        SqlAnswerRepository(engine, cipher),
    )
    conversation = NewConversation(uuid.uuid4(), OWNER, "Başlık", ModelPreference("auto", None))
    selection = Selection("auto", None, MODEL, None, None, "none")
    last: uuid.UUID | None = None
    for seq in range(1, turns + 1):
        question = (TextPart(str(seq) + "a" * 40_000),)
        turn = NewTurn(seq, uuid.uuid4(), question, uuid.uuid4(), selection)
        key = RequestKey(uuid.uuid4(), "hash")
        if last is None:
            await conversations.start(conversation, turn, key)
        else:
            await conversations.add_turn(OWNER, conversation.id, turn, key, after=last)
        await answers.complete(turn.answer_id, DONE, "Tamam")
        last = turn.answer_id
    return f"/v1/workspaces/{WORKSPACE}/conversations/{conversation.id}/context"


async def _context(client: AsyncClient, url: str) -> dict[str, Any]:
    response = await client.get(url)
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    assert_matches("ConversationContext", body)
    return body


async def _until_idle(client: AsyncClient, url: str) -> dict[str, Any]:
    async with asyncio.timeout(5):
        while True:
            body = await _context(client, url)
            if body["state"] == "idle":
                return body
            await asyncio.sleep(0.02)


async def test_topla_ozeti_cikarir_ve_hemen_kullandirir(
    client: AsyncClient, services: Services, engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    url = await _chat(engine, cipher)
    before = await _context(client, url)
    # 4 x 40 KB, sınır 475 KB.
    assert (before["fullness_percent"], before["state"]) == (33, "idle")
    assert (before["can_summarize"], before["summarized_until_seq"]) == (True, None)
    assert (await client.get(f"{url}/summary")).status_code == 404

    assert (await client.post(f"{url}/summary")).status_code == 202
    assert (await _context(client, url))["state"] == "summarizing"
    # Zaten özetleniyor, yeni iş başlamaz.
    assert (await client.post(f"{url}/summary")).status_code == 202
    services.gate.set()
    after = await _until_idle(client, url)

    # Son iki sıra aynen kalır.
    assert (after["summarized_until_seq"], after["can_summarize"]) == (2, False)
    assert len(services.asked) == 2
    assert services.asked[0]["model_id"] == str(MODEL)
    text = (await client.get(f"{url}/summary")).json()["text"]
    assert sorted(text.split("\n\n---\n\n")) == ["Özet 1", "Özet 2"]


async def test_ozetlenecek_mesaj_yoksa_topla_409_doner(
    client: AsyncClient, engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    url = await _chat(engine, cipher, turns=2)

    response = await client.post(f"{url}/summary")

    assert (response.status_code, response.json()["code"]) == (409, "nothing_to_summarize")


async def test_cikmayan_ozetten_sonra_sohbet_eskisi_gibi_kalir(
    client: AsyncClient, services: Services, engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    services.status = 500
    services.gate.set()
    url = await _chat(engine, cipher)

    assert (await client.post(f"{url}/summary")).status_code == 202

    after = await _until_idle(client, url)
    assert (after["summarized_until_seq"], after["can_summarize"]) == (None, True)


async def test_topla_cevap_sinirina_sayilir(
    client: AsyncClient, services: Services, engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    url = await _chat(engine, cipher)

    codes = [(await client.post(f"{url}/summary")).status_code for _ in range(3)]
    services.gate.set()

    assert codes == [202, 202, 429]


async def test_gunluk_sinir_doluyken_topla_calismaz(
    client: AsyncClient, services: Services, engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    services.is_day_full = True
    url = await _chat(engine, cipher)

    assert (await client.post(f"{url}/summary")).status_code == 503

    assert services.asked == []


async def test_baskasinin_sohbeti_bulunamaz(client: AsyncClient) -> None:
    url = f"/v1/workspaces/{WORKSPACE}/conversations/{uuid.uuid4()}/context"

    assert (await client.get(url)).status_code == 404
    assert (await client.get(f"{url}/summary")).status_code == 404
    assert (await client.post(f"{url}/summary")).status_code == 404


@pytest.mark.parametrize("is_enabled", [False])
async def test_ayar_kapaliyken_ozellik_gorunmez(
    client: AsyncClient, engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    url = await _chat(engine, cipher)

    assert (await _context(client, url))["enabled"] is False
    assert (await client.get(f"{url}/summary")).status_code == 404
    assert (await client.post(f"{url}/summary")).status_code == 409
