"""Mesaj okuma uçları: HTTP'den gerçek PostgreSQL'e kadar."""

import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from codit_platform.auth import User, current_user
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from jsonschema import Draft202012Validator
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
CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "openapi" / "chat.yaml"
WORKSPACE, CONVERSATION, MODEL = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
OWNER = Member(WORKSPACE, uuid.uuid4())
MESSAGES = f"/v1/workspaces/{WORKSPACE}/conversations/{CONVERSATION}/messages"
DONE = AnswerDone(MODEL, None, "stop", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840, "v1")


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
async def answers(engine: AsyncEngine, cipher: DataKeyCipher) -> list[uuid.UUID]:
    """İki sıralı sohbet. İlk cevap bitmiş, ikincisi sürüyor."""
    conversations = SqlConversationRepository(engine, cipher)
    selection = Selection("auto", None, MODEL, None, None, "none")
    turns = [
        NewTurn(seq, uuid.uuid4(), (TextPart(f"Soru {seq}"),), uuid.uuid4(), selection)
        for seq in (1, 2)
    ]
    auto = ModelPreference("auto", None)
    new = NewConversation(CONVERSATION, Member(WORKSPACE, uuid.uuid4()), "Başlık", auto)
    await conversations.start(new, turns[0], RequestKey(uuid.uuid4(), "hash"))
    await SqlAnswerRepository(engine, cipher).complete(turns[0].answer_id, DONE, "Cevap 1")
    await conversations.add_turn(
        OWNER,
        CONVERSATION,
        turns[1],
        RequestKey(uuid.uuid4(), "hash"),
        after=turns[0].answer_id,
    )
    return [turn.answer_id for turn in turns]


def _assert_message(body: Any) -> None:
    common = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))["components"]["schemas"]
    root = {"$ref": "#/components/schemas/Message", "components": {"schemas": common}}
    checker = Draft202012Validator.FORMAT_CHECKER
    assert list(Draft202012Validator(root, format_checker=checker).iter_errors(body)) == []


async def test_sohbet_imlecle_sayfa_sayfa_okunur(
    client: AsyncClient, answers: list[uuid.UUID]
) -> None:
    first = (await client.get(MESSAGES, params={"limit": 1})).json()
    second = (
        await client.get(MESSAGES, params={"limit": 1, "cursor": first["next_cursor"]})
    ).json()

    assert [(m["seq"], m["role"]) for m in first["items"]] == [(2, "assistant"), (2, "user")]
    assert [(m["seq"], m["role"]) for m in second["items"]] == [(1, "assistant"), (1, "user")]
    assert second["next_cursor"] is None
    for message in first["items"] + second["items"]:
        _assert_message(message)


async def test_bir_siranin_surumleri_istenir(client: AsyncClient, answers: list[uuid.UUID]) -> None:
    body = (await client.get(MESSAGES, params={"seq": 1})).json()

    assert {m["seq"] for m in body["items"]} == {1}
    assert body["next_cursor"] is None


async def test_biten_cevabin_metni_gorunur_surenin_gorunmez(
    client: AsyncClient, answers: list[uuid.UUID]
) -> None:
    finished, open_ = [
        (await client.get(f"/v1/workspaces/{WORKSPACE}/messages/{id_}")).json() for id_ in answers
    ]

    _assert_message(finished)
    assert (finished["status"], finished["content"]) == (
        "completed",
        [{"type": "text", "text": "Cevap 1"}],
    )
    assert (open_["status"], open_["content"], open_["completed_at"]) == ("pending", None, None)


@pytest.mark.parametrize("cursor", ["bozuk", "c2VxOi0x", "c2VxOjk5OTk5OTk5OTk5", "ş"])
async def test_bozuk_imlec_dogrulama_hatasidir(client: AsyncClient, cursor: str) -> None:
    response = await client.get(MESSAGES, params={"cursor": cursor})

    assert response.status_code == 422
    assert response.json()["errors"] == [{"field": "cursor", "code": "invalid"}]


async def test_baska_calisma_alani_ve_olmayan_kayit_404_doner(
    client: AsyncClient, answers: list[uuid.UUID]
) -> None:
    other = uuid.uuid4()
    paths = [
        # Sohbet var ama kullanıcı o çalışma alanında değil.
        f"/v1/workspaces/{other}/conversations/{CONVERSATION}/messages",
        f"/v1/workspaces/{other}/messages/{answers[0]}",
        f"/v1/workspaces/{WORKSPACE}/conversations/{other}/messages",
        f"/v1/workspaces/{WORKSPACE}/messages/{other}",
    ]

    for path in paths:
        response = await client.get(path)
        assert (response.status_code, response.json()["code"]) == (404, "not_found"), path


async def test_token_olmadan_okunamaz(app: FastAPI, client: AsyncClient) -> None:
    app.dependency_overrides.clear()

    assert (await client.get(MESSAGES)).status_code == 401
