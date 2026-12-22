"""Mesajların içinde arama ucu: HTTP'den gerçek PostgreSQL'e kadar."""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from chat_contract import assert_matches
from codit_platform.auth import User, current_user
from httpx2 import ASGITransport, AsyncClient
from sqlalchemy import insert, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters import search_limit
from chat_service.adapters.content_json import to_json
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.message_search import SqlSearchableMessages
from chat_service.adapters.tables import conversations, message_contents, messages
from chat_service.application import search_messages
from chat_service.application.search_messages import SearchMessages
from chat_service.config import ChatApiSettings
from chat_service.domain.content import TextPart
from chat_service.domain.owner import Member
from chat_service.main import create_app
from chat_service.ports.content_cipher import Purpose
from chat_service.ports.search_limit import SearchLimitError

pytestmark = pytest.mark.anyio
WORKSPACE, OTHER_WORKSPACE = uuid.uuid4(), uuid.uuid4()
OWNER = Member(WORKSPACE, uuid.uuid4())
SEARCH = f"/v1/workspaces/{WORKSPACE}/messages/search"
NOON = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


@dataclass(frozen=True)
class Reply:
    text: str
    status: str = "completed"
    is_image: bool = False


class Archive:
    """Testin sohbetleri. Her sıra bir soru ve cevabın sürümleridir."""

    def __init__(self, engine: AsyncEngine, cipher: DataKeyCipher) -> None:
        self._engine = engine
        self._cipher = cipher

    async def add(
        self,
        *turns: tuple[str, Sequence[Reply]],
        minutes: int = 0,
        workspace_id: uuid.UUID | None = WORKSPACE,
        **columns: Any,
    ) -> uuid.UUID:
        id_ = uuid.uuid4()
        title = self._cipher.encrypt(Purpose.TITLE, id_, b"Sohbet")
        owner: dict[str, Any] = {"workspace_id": workspace_id, "created_by": uuid.uuid4()}
        if workspace_id is None:
            owner = {"trial_session_id": uuid.uuid4()}
        rows = []
        for seq, (question, replies) in enumerate(turns, start=1):
            rows.append(_row(id_, seq, "user", 1, Reply(question)))
            rows += [_row(id_, seq, "assistant", n, r) for n, r in enumerate(replies, start=1)]
        async with self._engine.begin() as connection:
            await connection.execute(
                insert(conversations).values(
                    id=id_,
                    title_encrypted=title.ciphertext,
                    title_key_id=title.key_id,
                    updated_at=NOON + timedelta(minutes=minutes),
                    **owner,
                    **columns,
                )
            )
            for row, text in rows:
                await connection.execute(insert(messages).values(**row))
                sealed = self._cipher.encrypt(Purpose.BODY, row["id"], to_json((TextPart(text),)))
                await connection.execute(
                    insert(message_contents).values(
                        message_id=row["id"], body_encrypted=sealed.ciphertext, key_id=sealed.key_id
                    )
                )
        return id_

    async def set(self, conversation_id: uuid.UUID, **values: Any) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(
                update(conversations).where(conversations.c.id == conversation_id).values(**values)
            )

    async def break_contents(self) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(update(message_contents).values(body_encrypted=b"x" * 40))


def _row(
    conversation_id: uuid.UUID, seq: int, role: str, variant: int, reply: Reply
) -> tuple[dict[str, Any], str]:
    row: dict[str, Any] = {
        "id": uuid.uuid4(),
        "conversation_id": conversation_id,
        "seq": seq,
        "role": role,
        "variant": variant,
        "status": reply.status,
    }
    if role == "assistant":
        row |= {"selection_mode": "auto", "classifier_version": "none"}
        if reply.status == "failed":
            row["error_code"] = "provider_error"
        if reply.is_image:
            image = {"image_aspect": "square", "image_quality": "medium"}
            row |= image | {"media_job_id": uuid.uuid4()}
    return row, reply.text


@pytest.fixture
def archive(engine: AsyncEngine, cipher: DataKeyCipher) -> Archive:
    return Archive(engine, cipher)


@pytest.fixture
async def client(settings: ChatApiSettings, engine: AsyncEngine) -> AsyncIterator[AsyncClient]:
    app = create_app(settings)
    user = User(uuid.uuid4(), frozenset({WORKSPACE}), frozenset())
    app.dependency_overrides[current_user] = lambda: user
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://chat") as client,
    ):
        yield client


async def _search(client: AsyncClient, query: str) -> dict[str, Any]:
    response = await client.post(SEARCH, json={"query": query})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    for item in body["items"]:
        assert_matches("FoundMessage", item)
    return body


def _found(body: dict[str, Any]) -> list[tuple[str, int, str]]:
    return [(item["conversation_id"], item["seq"], item["role"]) for item in body["items"]]


async def test_her_sohbetin_eslesen_en_yeni_mesaji_doner(
    client: AsyncClient, archive: Archive
) -> None:
    old = await archive.add(("Roma gezisi", [Reply("Kolezyum'a git.")]), minutes=1)
    new = await archive.add(
        ("ROMA nerede?", [Reply("İtalya'da.")]),
        ("Roma'da ne yenir?", [Reply("Roma'da makarna yenir.")]),
        ("Teşekkürler", [Reply("Rica ederim.")]),
        minutes=2,
    )
    await archive.add(("Paris", [Reply("Fransa'da.")]), minutes=3)

    body = await _search(client, " roma ")

    assert _found(body) == [(str(new), 2, "assistant"), (str(old), 1, "user")]
    assert (body["has_more"], body["is_partial"]) == (False, False)
    first = body["items"][0]
    assert first["title"] == "Sohbet"
    assert first["snippet"] == [
        {"text": "Roma", "is_match": True},
        {"text": "'da makarna yenir.", "is_match": False},
    ]


async def test_butun_kelimeler_ayni_mesajda_gecmeli(client: AsyncClient, archive: Archive) -> None:
    await archive.add(("Roma", [Reply("Makarna")]))

    assert (await _search(client, "roma makarna"))["items"] == []


@pytest.mark.parametrize(
    ("replies", "is_found"),
    [
        ([Reply("hedef"), Reply("başka")], False),
        ([Reply("başka"), Reply("hedef")], True),
        # Hata veren, süren ve boş sürüm güncel cevap değildir.
        ([Reply("hedef"), Reply("başka", "failed")], True),
        ([Reply("hedef"), Reply("başka", "streaming")], True),
        ([Reply("hedef"), Reply("  ", "cancelled")], True),
        ([Reply("hedef", "cancelled")], True),
        ([Reply("hedef", "failed")], False),
        # Tarifi kullanıcı görmez.
        ([Reply("hedef", is_image=True)], False),
    ],
)
async def test_yalnizca_ekrandaki_cevap_aranir(
    client: AsyncClient, archive: Archive, replies: list[Reply], is_found: bool
) -> None:
    await archive.add(("Soru", replies))

    assert bool((await _search(client, "hedef"))["items"]) is is_found


async def test_baskasinin_ve_silinmis_sohbetin_mesaji_cikmaz(
    client: AsyncClient, archive: Archive
) -> None:
    turn = ("hedef", [Reply("hedef")])
    await archive.add(turn, workspace_id=OTHER_WORKSPACE)
    await archive.add(turn, workspace_id=None)
    await archive.add(turn, deleted_at=NOON, purge_after=NOON)

    assert (await _search(client, "hedef"))["items"] == []
    other = f"/v1/workspaces/{OTHER_WORKSPACE}/messages/search"
    assert (await client.post(other, json={"query": "hedef"})).status_code == 404


async def test_yirmi_sohbette_durur(client: AsyncClient, archive: Archive) -> None:
    for _ in range(20):
        await archive.add(("hedef", []))
    exact = await _search(client, "hedef")
    await archive.add(("hedef", []))
    over = await _search(client, "hedef")

    assert (len(exact["items"]), exact["has_more"]) == (20, False)
    assert (len(over["items"]), over["has_more"]) == (20, True)


@pytest.mark.parametrize(
    ("name", "value"), [("MAX_MESSAGES", 1), ("MAX_CONVERSATIONS", 1), ("MAX_SECONDS", 0.0)]
)
async def test_eskilere_bakilamadiysa_soylenir(
    client: AsyncClient, archive: Archive, monkeypatch: pytest.MonkeyPatch, name: str, value: float
) -> None:
    monkeypatch.setattr(search_messages, name, value)
    monkeypatch.setattr(search_messages, "GROUP_MESSAGES", 1)
    await archive.add(("hedef", []), minutes=1)
    await archive.add(("başka", []), minutes=2)

    body = await _search(client, "hedef")

    assert (body["items"], body["is_partial"]) == ([], True)


@pytest.mark.parametrize(("name", "value"), [("GROUP_BYTES", 1), ("CONVERSATION_BATCH", 1)])
async def test_gruplara_bolunen_arama_ayni_sonucu_verir(
    client: AsyncClient, archive: Archive, monkeypatch: pytest.MonkeyPatch, name: str, value: int
) -> None:
    first = await archive.add(("Soru", [Reply("hedef"), Reply("başka")]), ("hedef", []), minutes=2)
    second = await archive.add(("hedef", [Reply("hedef"), Reply("başka")]), minutes=1)
    monkeypatch.setattr(search_messages, name, value)

    body = await _search(client, "hedef")

    assert _found(body) == [(str(first), 2, "user"), (str(second), 1, "user")]


async def test_cozulemeyen_mesaj_aramayi_durdurmaz(
    client: AsyncClient, archive: Archive, caplog: pytest.LogCaptureFixture
) -> None:
    await archive.add(("hedef bozuk", []), minutes=2)
    await archive.break_contents()
    good = await archive.add(("hedef", []), minutes=1)

    body = await _search(client, "hedef")

    assert _found(body) == [(str(good), 1, "user")]
    assert [r.message for r in caplog.records].count("message.content_unreadable") == 1


async def test_aranan_metin_loglara_ve_hataya_yazilmaz(
    client: AsyncClient, archive: Archive, caplog: pytest.LogCaptureFixture
) -> None:
    secret = "gizlikelime"
    await archive.add((secret, []))
    with caplog.at_level(logging.DEBUG):
        found = await client.post(SEARCH, json={"query": secret})
        refused = await client.post(SEARCH, json={"query": secret * 20})

    assert (found.status_code, refused.status_code) == (200, 422)
    assert secret not in refused.text
    assert not [r for r in caplog.records if secret in f"{r.getMessage()} {r.__dict__}"]


@pytest.mark.parametrize("query", ["", "  ab ", None])
async def test_kisa_arama_kabul_edilmez(client: AsyncClient, query: str | None) -> None:
    assert (await client.post(SEARCH, json={"query": query})).status_code == 422


async def test_aranacak_harf_kalmazsa_sonuc_bostur(client: AsyncClient) -> None:
    body = await _search(client, "\u0301\u0301\u0301")
    assert body == {"items": [], "has_more": False, "is_partial": False}


async def test_siniri_dolunca_bekletilir_ama_basliklarda_arama_surer(
    settings: ChatApiSettings, engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(search_limit, "MESSAGE_SEARCHES_PER_MINUTE", 1)
    app = create_app(settings)
    user = User(uuid.uuid4(), frozenset({WORKSPACE}), frozenset())
    app.dependency_overrides[current_user] = lambda: user
    titles = f"/v1/workspaces/{WORKSPACE}/conversations/search"
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://chat") as client,
    ):
        assert (await client.post(SEARCH, json={"query": "hedef"})).status_code == 200
        refused = await client.post(SEARCH, json={"query": "hedef"})
        by_title = await client.post(titles, json={"query": "hedef"})

    assert (refused.status_code, refused.json()["code"]) == (429, "rate_limited")
    assert 50 <= int(refused.headers["retry-after"]) <= 60
    assert by_title.status_code == 200


class NoLimit:
    async def check(self, person_id: uuid.UUID) -> None:
        return None


class SlowMessages(SqlSearchableMessages):
    """Mesajları okurken, geç işaretlenene kadar bekler."""

    def __init__(self, engine: AsyncEngine, cipher: DataKeyCipher) -> None:
        super().__init__(engine, cipher)
        self.go = asyncio.Event()
        self.waiting = 0
        self.two_wait = asyncio.Event()
        self.reads = 0

    async def conversations(self, owner: Member, limit: int) -> list[uuid.UUID]:
        self.waiting += 1
        if self.waiting == 2:
            self.two_wait.set()
        await self.go.wait()
        return await super().conversations(owner, limit)

    async def contents(self, owner: Member, message_ids: Sequence[uuid.UUID]) -> Any:
        self.reads += 1
        return await super().contents(owner, message_ids)


async def _here() -> bool:
    return False


async def _gone() -> bool:
    return True


async def test_ayni_anda_en_cok_iki_arama_calisir(
    engine: AsyncEngine, cipher: DataKeyCipher, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(search_messages, "MAX_WAIT_SECONDS", 0.05)
    stored = SlowMessages(engine, cipher)
    search = SearchMessages(stored, NoLimit())
    running = [asyncio.create_task(search(OWNER, "hedef", _here)) for _ in range(2)]
    async with asyncio.timeout(5):
        await stored.two_wait.wait()

    with pytest.raises(SearchLimitError):
        await search(OWNER, "hedef", _here)
    stored.go.set()
    await asyncio.gather(*running)

    # Biten aramalar yerlerini geri verdi.
    assert (await search(OWNER, "hedef", _here)).items == []


async def test_kullanici_vazgecince_arama_durur(
    engine: AsyncEngine, cipher: DataKeyCipher, archive: Archive, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(search_messages, "GROUP_MESSAGES", 1)
    await archive.add(*[(f"Soru {n}", []) for n in range(5)])
    stored = SlowMessages(engine, cipher)
    stored.go.set()

    await SearchMessages(stored, NoLimit())(OWNER, "hedef", _gone)

    assert stored.reads == 1


async def test_arama_surerken_silinen_sohbet_donmez(
    engine: AsyncEngine, cipher: DataKeyCipher, archive: Archive
) -> None:
    id_ = await archive.add(("hedef", []))

    async def delete() -> bool:
        await archive.set(id_, deleted_at=NOON, purge_after=NOON)
        return False

    search = SearchMessages(SqlSearchableMessages(engine, cipher), NoLimit())

    assert (await search(OWNER, "hedef", delete)).items == []
