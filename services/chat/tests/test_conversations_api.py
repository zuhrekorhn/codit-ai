"""Sohbet listesi ve tek sohbet uçları: HTTP'den gerçek PostgreSQL'e kadar."""

import base64
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from codit_platform.auth import User, current_user
from httpx2 import ASGITransport, AsyncClient
from jsonschema import Draft202012Validator
from sqlalchemy import func, insert, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.tables import conversations
from chat_service.config import ChatApiSettings
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ModelPreference,
    NewConversation,
    NewTurn,
    RequestKey,
    Selection,
)
from chat_service.main import create_app
from chat_service.ports.content_cipher import Purpose

pytestmark = pytest.mark.anyio
CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "openapi" / "chat.yaml"
WORKSPACE, OTHER_WORKSPACE, MODEL = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
CONVERSATIONS = f"/v1/workspaces/{WORKSPACE}/conversations"
NOON = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)


class Chats:
    """Testin sohbetleri."""

    def __init__(self, engine: AsyncEngine, cipher: DataKeyCipher) -> None:
        self._engine = engine
        self._cipher = cipher
        self._repository = SqlConversationRepository(engine, cipher)

    async def add(
        self,
        title: str,
        *,
        minutes: int = 0,
        workspace_id: uuid.UUID = WORKSPACE,
        preference: ModelPreference | None = None,
    ) -> uuid.UUID:
        """Öğleden minutes dakika sonra en son konuşulmuş bir sohbet."""
        new = NewConversation(
            uuid.uuid4(),
            workspace_id,
            uuid.uuid4(),
            title,
            preference or ModelPreference("auto", None),
        )
        selection = Selection("auto", None, MODEL, None, None, "none")
        turn = NewTurn(1, uuid.uuid4(), (TextPart("Soru"),), uuid.uuid4(), selection)
        await self._repository.start(new, turn, RequestKey(uuid.uuid4(), "hash"))
        await self.set(new.id, updated_at=NOON + timedelta(minutes=minutes, microseconds=123456))
        return new.id

    async def add_trial(self) -> None:
        """Misafirin hesaba bağlanmamış sohbeti."""
        id_ = uuid.uuid4()
        title = self._cipher.encrypt(Purpose.TITLE, id_, b"Misafir")
        async with self._engine.begin() as connection:
            await connection.execute(
                insert(conversations).values(
                    id=id_,
                    trial_session_id=uuid.uuid4(),
                    title_encrypted=title.ciphertext,
                    title_key_id=title.key_id,
                )
            )

    async def set(self, conversation_id: uuid.UUID, **values: Any) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(
                update(conversations).where(conversations.c.id == conversation_id).values(**values)
            )

    async def delete(self, conversation_id: uuid.UUID) -> None:
        await self.set(conversation_id, deleted_at=func.now(), purge_after=func.now())


@pytest.fixture
def chats(engine: AsyncEngine, cipher: DataKeyCipher) -> Chats:
    return Chats(engine, cipher)


@pytest.fixture
async def client(settings: ChatApiSettings, engine: AsyncEngine) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    app.dependency_overrides[current_user] = lambda: User(
        uuid.uuid4(), frozenset({WORKSPACE}), frozenset()
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://chat") as client,
    ):
        yield client


def _assert_conversation(body: Any) -> None:
    schemas = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))["components"]["schemas"]
    root = {"$ref": "#/components/schemas/Conversation", "components": {"schemas": schemas}}
    checker = Draft202012Validator.FORMAT_CHECKER
    assert list(Draft202012Validator(root, format_checker=checker).iter_errors(body)) == []


async def test_liste_en_son_konusulandan_baslar_ve_sayfa_sayfa_gelir(
    client: AsyncClient, chats: Chats
) -> None:
    for title, minutes in (("Orta", 2), ("Yeni", 3), ("Eski", 1)):
        await chats.add(title, minutes=minutes)

    first = (await client.get(CONVERSATIONS, params={"limit": 2})).json()
    second = (
        await client.get(CONVERSATIONS, params={"limit": 2, "cursor": first["next_cursor"]})
    ).json()

    assert [item["title"] for item in first["items"]] == ["Yeni", "Orta"]
    assert [item["title"] for item in second["items"]] == ["Eski"]
    assert second["next_cursor"] is None
    for item in first["items"] + second["items"]:
        _assert_conversation(item)


async def test_ayni_anda_guncellenen_sohbetler_atlanmaz(client: AsyncClient, chats: Chats) -> None:
    ids = {str(await chats.add(f"Sohbet {number}")) for number in range(3)}

    seen: list[str] = []
    cursor: str | None = None
    while len(seen) < 3:
        params = {"limit": "1"} | ({} if cursor is None else {"cursor": cursor})
        page = (await client.get(CONVERSATIONS, params=params)).json()
        seen += [item["id"] for item in page["items"]]
        cursor = page["next_cursor"]

    assert (set(seen), cursor) == (ids, None)


async def test_listede_yalnizca_bu_alanin_silinmemis_sohbetleri_var(
    client: AsyncClient, chats: Chats
) -> None:
    await chats.add("Benim")
    await chats.delete(await chats.add("Silinen"))
    await chats.add("Başkasının", workspace_id=OTHER_WORKSPACE)
    await chats.add_trial()

    body = (await client.get(CONVERSATIONS)).json()

    assert [item["title"] for item in body["items"]] == ["Benim"]


async def test_sohbeti_olmayan_kullanici_bos_liste_alir(client: AsyncClient) -> None:
    response = await client.get(CONVERSATIONS)

    assert (response.status_code, response.json()) == (200, {"items": [], "next_cursor": None})


async def test_tek_sohbet_okunur(client: AsyncClient, chats: Chats) -> None:
    id_ = await chats.add("Gezi planı", preference=ModelPreference("manual", MODEL))

    body = (await client.get(f"{CONVERSATIONS}/{id_}")).json()

    _assert_conversation(body)
    assert (body["id"], body["title"]) == (str(id_), "Gezi planı")
    assert (body["selection_mode"], body["selected_model_id"]) == ("manual", str(MODEL))


async def test_silinen_ve_baskasinin_sohbeti_okunamaz(client: AsyncClient, chats: Chats) -> None:
    deleted = await chats.add("Silinen")
    await chats.delete(deleted)
    other = await chats.add("Başkasının", workspace_id=OTHER_WORKSPACE)

    for path in (
        f"{CONVERSATIONS}/{deleted}",
        f"{CONVERSATIONS}/{other}",
        f"/v1/workspaces/{OTHER_WORKSPACE}/conversations/{other}",
        f"/v1/workspaces/{OTHER_WORKSPACE}/conversations",
    ):
        response = await client.get(path)
        assert (response.status_code, response.json()["code"]) == (404, "not_found"), path


@pytest.mark.parametrize(
    "position",
    [
        # Değeri doğru ama başka bir listenin imleci.
        f"created:2026-12-14T12:00:00+00:00|{MODEL}",
        "updated:dün",
        f"updated:2026-12-14T12:00:00+00:00|{MODEL}x",
        # Saat dilimi olmayan zaman.
        f"updated:2026-12-14T12:00:00|{MODEL}",
    ],
)
async def test_bozuk_imlec_dogrulama_hatasidir(client: AsyncClient, position: str) -> None:
    cursor = base64.urlsafe_b64encode(position.encode()).decode()

    response = await client.get(CONVERSATIONS, params={"cursor": cursor})

    assert response.status_code == 422
    assert response.json()["errors"] == [{"field": "cursor", "code": "invalid"}]
