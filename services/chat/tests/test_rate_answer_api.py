"""Cevabı beğenme ucu: HTTP'den gerçek PostgreSQL'e kadar."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from codit_platform.auth import User, current_user
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient, Response
from jsonschema import Draft202012Validator
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.answers import SqlAnswerRepository
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.tables import conversations, message_ratings
from chat_service.config import ChatApiSettings
from chat_service.domain.completion import AnswerDone, AnswerFailed
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ModelPreference,
    NewConversation,
    NewTurn,
    NewVersion,
    RequestKey,
    Selection,
)
from chat_service.domain.owner import Member
from chat_service.main import create_app

pytestmark = pytest.mark.anyio
CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "openapi" / "chat.yaml"
WORKSPACE, CONVERSATION, MODEL = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
OWNER = Member(WORKSPACE, uuid.uuid4())
QUESTION, FIRST, SECOND = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
MESSAGES = f"/v1/workspaces/{WORKSPACE}/messages"
CONVERSATION_PATH = f"/v1/workspaces/{WORKSPACE}/conversations/{CONVERSATION}"
SELECTION = Selection("auto", None, MODEL, None, None, "none")
DONE = AnswerDone(MODEL, None, "stop", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840, "v1")
CANCELLED = AnswerDone(
    MODEL, None, "cancelled", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840, "v1"
)


@pytest.fixture
def app(settings: ChatApiSettings) -> FastAPI:
    app = create_app(settings)
    app.dependency_overrides[current_user] = lambda: User(
        uuid.uuid4(), frozenset({WORKSPACE}), frozenset()
    )
    return app


@pytest.fixture
async def client(app: FastAPI, engine: AsyncEngine) -> AsyncIterator[AsyncClient]:
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://chat") as client,
    ):
        yield client


class Chat:
    """Tek sorulu sohbet. İlk cevabı (FIRST) hâlâ açıktır, test istediği sonuçla kapatır."""

    def __init__(self, engine: AsyncEngine, cipher: DataKeyCipher) -> None:
        self._conversations = SqlConversationRepository(engine, cipher)
        self._answers = SqlAnswerRepository(engine, cipher)

    async def start(self) -> None:
        auto = ModelPreference("auto", None)
        await self._conversations.start(
            NewConversation(CONVERSATION, Member(WORKSPACE, uuid.uuid4()), "Başlık", auto),
            NewTurn(1, QUESTION, (TextPart("Soru"),), FIRST, SELECTION),
            RequestKey(uuid.uuid4(), "hash"),
        )

    async def finish(
        self, answer_id: uuid.UUID, result: AnswerDone | AnswerFailed = DONE, text: str = "Cevap"
    ) -> None:
        if isinstance(result, AnswerDone):
            await self._answers.complete(answer_id, result, text)
        else:
            await self._answers.fail(answer_id, result)

    async def regenerate(self) -> None:
        await self._conversations.add_version(
            OWNER,
            CONVERSATION,
            NewVersion(1, 2, SECOND, SELECTION),
            RequestKey(uuid.uuid4(), "hash"),
            after=FIRST,
        )
        await self.finish(SECOND, text="Yeni cevap")


@pytest.fixture
async def chat(engine: AsyncEngine, cipher: DataKeyCipher) -> Chat:
    chat = Chat(engine, cipher)
    await chat.start()
    return chat


async def _rate(client: AsyncClient, message_id: uuid.UUID, rating: str | None) -> Response:
    return await client.put(f"{MESSAGES}/{message_id}/rating", json={"rating": rating})


async def _ratings(client: AsyncClient, **params: Any) -> dict[str, str | None]:
    """Mesaj listesindeki seçimler, mesajın kimliğine göre."""
    body = (await client.get(f"{CONVERSATION_PATH}/messages", params=params)).json()
    return {message["id"]: message["rating"] for message in body["items"]}


def _assert_message(body: Any) -> None:
    schemas = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))["components"]["schemas"]
    root = {"$ref": "#/components/schemas/Message", "components": {"schemas": schemas}}
    checker = Draft202012Validator.FORMAT_CHECKER
    assert list(Draft202012Validator(root, format_checker=checker).iter_errors(body)) == []


async def test_begeni_sayfa_yenilenince_kalir(client: AsyncClient, chat: Chat) -> None:
    await chat.finish(FIRST)
    assert await _ratings(client) == {str(FIRST): None, str(QUESTION): None}

    response = await _rate(client, FIRST, "like")

    assert (response.status_code, response.json()["rating"]) == (200, "like")
    _assert_message(response.json())
    assert await _ratings(client) == {str(FIRST): "like", str(QUESTION): None}
    assert (await client.get(f"{MESSAGES}/{FIRST}")).json() == response.json()


async def test_secim_degistirilir_ve_geri_alinir(client: AsyncClient, chat: Chat) -> None:
    await chat.finish(FIRST)

    # Aynı seçim ikinci kez gelebilir, hiç yapılmamış bir seçim de geri alınabilir.
    for rating in (None, "like", "dislike", "dislike", None, None, "like"):
        response = await _rate(client, FIRST, rating)

        assert (response.status_code, response.json()["rating"]) == (200, rating)
        assert (await _ratings(client))[str(FIRST)] == rating


async def test_ayni_anda_gelen_secimlerden_biri_kalir(
    client: AsyncClient, chat: Chat, engine: AsyncEngine
) -> None:
    await chat.finish(FIRST)

    responses = await asyncio.gather(*(_rate(client, FIRST, "like") for _ in range(5)))

    assert {response.status_code for response in responses} == {200}
    async with engine.connect() as connection:
        rows = (await connection.execute(select(message_ratings.c.message_id))).scalars().all()
    assert rows == [FIRST]


async def test_her_cevap_surumunun_secimi_ayridir(client: AsyncClient, chat: Chat) -> None:
    await chat.finish(FIRST)
    await _rate(client, FIRST, "dislike")
    await chat.regenerate()

    # Yeni sürüm eskisinin seçimini almaz.
    assert await _ratings(client) == {str(SECOND): None, str(QUESTION): None}
    await _rate(client, SECOND, "like")

    assert await _ratings(client, seq=1) == {
        str(SECOND): "like",
        str(FIRST): "dislike",
        str(QUESTION): None,
    }


async def test_durdurulan_cevabin_gelen_kismi_isaretlenir(client: AsyncClient, chat: Chat) -> None:
    await chat.finish(FIRST, CANCELLED, "Yarım cev")

    assert (await _rate(client, FIRST, "dislike")).status_code == 200


async def test_soru_ve_bitmemis_cevap_isaretlenemez(client: AsyncClient, chat: Chat) -> None:
    for message_id in (QUESTION, FIRST):
        response = await _rate(client, message_id, "like")

        assert (response.status_code, response.json()["code"]) == (409, "cannot_rate")


@pytest.mark.parametrize(
    "result",
    [AnswerFailed.without_usage(MODEL, "timeout"), CANCELLED],
    ids=["hatali", "metni-olmayan"],
)
async def test_metni_olmayan_cevap_isaretlenemez(
    client: AsyncClient, chat: Chat, result: AnswerDone | AnswerFailed
) -> None:
    await chat.finish(FIRST, result, "")

    response = await _rate(client, FIRST, "like")

    assert (response.status_code, response.json()["code"]) == (409, "cannot_rate")


async def test_baskasinin_cevabi_isaretlenemez(
    client: AsyncClient, chat: Chat, engine: AsyncEngine
) -> None:
    await chat.finish(FIRST)
    async with engine.begin() as connection:
        await connection.execute(update(conversations).values(workspace_id=uuid.uuid4()))
    other = uuid.uuid4()

    for path in (
        # Cevap başka bir çalışma alanının.
        f"{MESSAGES}/{FIRST}/rating",
        f"{MESSAGES}/{other}/rating",
        # Kullanıcı bu çalışma alanında değil.
        f"/v1/workspaces/{other}/messages/{FIRST}/rating",
    ):
        response = await client.put(path, json={"rating": "like"})
        assert (response.status_code, response.json()["code"]) == (404, "not_found"), path

    async with engine.connect() as connection:
        count = select(func.count()).select_from(message_ratings)
        assert (await connection.execute(count)).scalar_one() == 0


async def test_silinmis_sohbetin_cevabi_isaretlenemez(client: AsyncClient, chat: Chat) -> None:
    await chat.finish(FIRST)
    await client.delete(CONVERSATION_PATH)

    assert (await _rate(client, FIRST, "like")).status_code == 404


@pytest.mark.parametrize("body", [{}, {"rating": "harika"}, {"rating": 1}])
async def test_gecersiz_secim_dogrulama_hatasidir(
    client: AsyncClient, chat: Chat, body: dict[str, Any]
) -> None:
    await chat.finish(FIRST)

    response = await client.put(f"{MESSAGES}/{FIRST}/rating", json=body)

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")


async def test_secim_sohbeti_listede_one_tasimaz(client: AsyncClient, chat: Chat) -> None:
    await chat.finish(FIRST)
    before = (await client.get(CONVERSATION_PATH)).json()

    await _rate(client, FIRST, "like")

    assert (await client.get(CONVERSATION_PATH)).json() == before


async def test_token_olmadan_isaretlenemez(app: FastAPI, client: AsyncClient) -> None:
    app.dependency_overrides.clear()

    assert (await _rate(client, FIRST, "like")).status_code == 401
