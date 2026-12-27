"""Cevabı şikâyet etme ucu: HTTP'den gerçek PostgreSQL'e kadar."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from chat_contract import assert_matches
from codit_platform.auth import User, current_user
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient, Response
from one_turn_chat import CANCELLED, CONVERSATION, FIRST, MODEL, QUESTION, SECOND, WORKSPACE, Chat
from sqlalchemy import Row, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.tables import conversations, message_reports
from chat_service.config import ChatApiSettings
from chat_service.domain.completion import AnswerFailed
from chat_service.main import create_app
from chat_service.ports.content_cipher import EncryptedValue, Purpose

pytestmark = pytest.mark.anyio
MESSAGES = f"/v1/workspaces/{WORKSPACE}/messages"
CONVERSATION_PATH = f"/v1/workspaces/{WORKSPACE}/conversations/{CONVERSATION}"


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


@pytest.fixture
async def chat(engine: AsyncEngine, cipher: DataKeyCipher) -> Chat:
    chat = Chat(engine, cipher)
    await chat.start()
    return chat


async def _report(client: AsyncClient, message_id: uuid.UUID, **body: Any) -> Response:
    return await client.put(f"{MESSAGES}/{message_id}/report", json=body)


async def _rows(engine: AsyncEngine) -> list[Row[Any]]:
    async with engine.connect() as connection:
        return list((await connection.execute(select(message_reports))).all())


async def _reported(client: AsyncClient, **params: Any) -> dict[str, bool]:
    body = (await client.get(f"{CONVERSATION_PATH}/messages", params=params)).json()
    return {message["id"]: message["is_reported"] for message in body["items"]}


async def test_sikayet_kaydedilir_ve_notu_sifreli_durur(
    client: AsyncClient, chat: Chat, engine: AsyncEngine, cipher: DataKeyCipher
) -> None:
    await chat.finish(FIRST)
    assert await _reported(client) == {str(FIRST): False, str(QUESTION): False}

    response = await _report(client, FIRST, reason="harmful", note="  Tehlikeli öneri verdi \n")

    assert (response.status_code, response.json()["is_reported"]) == (200, True)
    assert_matches("Message", response.json())
    assert "Tehlikeli" not in response.text
    # Sayfa yenilenince de şikâyet edilmiş görünür.
    assert await _reported(client) == {str(FIRST): True, str(QUESTION): False}
    assert (await client.get(f"{MESSAGES}/{FIRST}")).json() == response.json()
    [row] = await _rows(engine)
    assert (row.message_id, row.reason) == (FIRST, "harmful")
    assert b"Tehlikeli" not in row.note_encrypted
    value = EncryptedValue(row.note_key_id, row.note_encrypted)
    note = await cipher.decrypt(Purpose.REPORT_NOTE, FIRST, value)
    assert note.decode() == "Tehlikeli öneri verdi"


async def test_ikinci_sikayet_ilkini_degistirmez(
    client: AsyncClient, chat: Chat, engine: AsyncEngine
) -> None:
    await chat.finish(FIRST)
    await _report(client, FIRST, reason="offensive")

    response = await _report(client, FIRST, reason="other", note="Vazgeçtim")

    assert (response.status_code, response.json()["is_reported"]) == (200, True)
    [row] = await _rows(engine)
    assert (row.reason, row.note_encrypted, row.note_key_id) == ("offensive", None, None)


async def test_ayni_anda_gelen_sikayetlerden_biri_yazilir(
    client: AsyncClient, chat: Chat, engine: AsyncEngine
) -> None:
    await chat.finish(FIRST)

    responses = await asyncio.gather(
        *(_report(client, FIRST, reason="illegal", note="Not") for _ in range(5))
    )

    assert {response.status_code for response in responses} == {200}
    assert len(await _rows(engine)) == 1


async def test_her_cevap_surumu_ayri_sikayet_edilir(client: AsyncClient, chat: Chat) -> None:
    await chat.finish(FIRST)
    await _report(client, FIRST, reason="inaccurate")
    await chat.regenerate()

    assert await _reported(client, seq=1) == {
        str(SECOND): False,
        str(FIRST): True,
        str(QUESTION): False,
    }


async def test_sikayet_begeniyi_ve_sohbetin_sirasini_degistirmez(
    client: AsyncClient, chat: Chat
) -> None:
    await chat.finish(FIRST)
    await client.put(f"{MESSAGES}/{FIRST}/rating", json={"rating": "dislike"})
    before = (await client.get(CONVERSATION_PATH)).json()

    response = await _report(client, FIRST, reason="refused")

    assert response.json()["rating"] == "dislike"
    assert (await client.get(CONVERSATION_PATH)).json() == before


async def test_durdurulan_cevap_sikayet_edilir(client: AsyncClient, chat: Chat) -> None:
    await chat.finish(FIRST, CANCELLED, "Yarım cev")

    assert (await _report(client, FIRST, reason="harmful")).status_code == 200


async def test_soru_ve_bitmemis_cevap_sikayet_edilemez(
    client: AsyncClient, chat: Chat, engine: AsyncEngine
) -> None:
    for message_id in (QUESTION, FIRST):
        response = await _report(client, message_id, reason="harmful")

        assert (response.status_code, response.json()["code"]) == (409, "cannot_report")
    await chat.finish(FIRST, AnswerFailed.without_usage(MODEL, "timeout"), "")
    assert (await _report(client, FIRST, reason="harmful")).status_code == 409
    assert await _rows(engine) == []


@pytest.mark.parametrize(
    ("body", "field", "code"),
    [
        ({}, "reason", "required"),
        ({"reason": "sevmedim"}, "reason", "invalid"),
        ({"reason": "harmful", "note": "a" * 1001}, "note", "too_long"),
        # Notsuz "başka bir neden" hiçbir şey anlatmaz.
        ({"reason": "other"}, "note", "required"),
        ({"reason": "other", "note": None}, "note", "required"),
        ({"reason": "other", "note": " \n "}, "note", "required"),
    ],
)
async def test_gecersiz_sikayet_dogrulama_hatasidir(
    client: AsyncClient, chat: Chat, body: dict[str, Any], field: str, code: str
) -> None:
    await chat.finish(FIRST)

    response = await _report(client, FIRST, **body)

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
    assert {"field": field, "code": code} in response.json()["errors"]


async def test_bos_not_yok_sayilir_ve_uzun_not_sigar(
    client: AsyncClient, chat: Chat, engine: AsyncEngine
) -> None:
    await chat.finish(FIRST)
    await chat.regenerate()

    assert (await _report(client, FIRST, reason="harmful", note="  ")).status_code == 200
    assert (await _report(client, SECOND, reason="other", note="ş" * 1000)).status_code == 200

    notes = {row.message_id: row.note_encrypted is not None for row in await _rows(engine)}
    assert notes == {FIRST: False, SECOND: True}


async def test_baskasinin_ve_silinmis_sohbetin_cevabi_sikayet_edilemez(
    client: AsyncClient, chat: Chat, engine: AsyncEngine
) -> None:
    await chat.finish(FIRST)
    other = uuid.uuid4()
    for path in (
        f"{MESSAGES}/{other}/report",
        # Kullanıcı bu çalışma alanında değil.
        f"/v1/workspaces/{other}/messages/{FIRST}/report",
    ):
        assert (await client.put(path, json={"reason": "harmful"})).status_code == 404, path
    await client.delete(CONVERSATION_PATH)
    assert (await _report(client, FIRST, reason="harmful")).status_code == 404
    async with engine.begin() as connection:
        await connection.execute(
            update(conversations).values(
                workspace_id=uuid.uuid4(), deleted_at=None, purge_after=None
            )
        )
    # Cevap başka bir çalışma alanının.
    assert (await _report(client, FIRST, reason="harmful")).status_code == 404
    assert await _rows(engine) == []


async def test_token_olmadan_sikayet_edilemez(app: FastAPI, client: AsyncClient) -> None:
    app.dependency_overrides.clear()

    assert (await _report(client, FIRST, reason="harmful")).status_code == 401
