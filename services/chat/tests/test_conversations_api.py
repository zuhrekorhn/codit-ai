"""Sohbet listesi, okuma, değiştirme ve silme uçları: HTTP'den gerçek PostgreSQL'e kadar."""

import base64
import logging
import uuid
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
import yaml
from codit_platform.auth import User, current_user
from httpx2 import ASGITransport, AsyncClient, Response
from jsonschema import Draft202012Validator
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters import search_limit
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.tables import conversations, messages
from chat_service.application import manage_conversations
from chat_service.config import ChatApiSettings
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
            Member(workspace_id, uuid.uuid4()),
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

    async def add_many(self, title: str, count: int) -> None:
        """Mesajsız sohbetler. Sıraları önemsizdir."""
        rows = []
        for _ in range(count):
            id_ = uuid.uuid4()
            sealed = self._cipher.encrypt(Purpose.TITLE, id_, title.encode())
            values = {"title_encrypted": sealed.ciphertext, "title_key_id": sealed.key_id}
            owner = {"workspace_id": WORKSPACE, "created_by": uuid.uuid4()}
            rows.append({"id": id_, "updated_at": NOON} | values | owner)
        async with self._engine.begin() as connection:
            await connection.execute(insert(conversations), rows)

    async def set(self, conversation_id: uuid.UUID, **values: Any) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(
                update(conversations).where(conversations.c.id == conversation_id).values(**values)
            )

    async def delete(self, conversation_id: uuid.UUID) -> None:
        await self.set(conversation_id, deleted_at=func.now(), purge_after=func.now())


class Upstream:
    """Keycloak ile model'in yerine geçer. Durdurulması istenen cevapları tutar."""

    def __init__(self) -> None:
        self.cancelled: list[str] = []

    async def __call__(self, request: httpx2.Request) -> Response:
        if request.url.host != "model":
            return Response(200, json={"access_token": "servis-token", "expires_in": 300})
        self.cancelled.append(request.url.path)
        return Response(202)


@pytest.fixture
def upstream() -> Upstream:
    return Upstream()


@pytest.fixture
def chats(engine: AsyncEngine, cipher: DataKeyCipher) -> Chats:
    return Chats(engine, cipher)


@pytest.fixture
async def client(
    settings: ChatApiSettings, engine: AsyncEngine, upstream: Upstream
) -> AsyncIterator[AsyncClient]:
    app = create_app(settings, transport=httpx2.MockTransport(upstream))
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


async def test_baslik_degisir_ama_listedeki_yeri_degismez(
    client: AsyncClient, engine: AsyncEngine, chats: Chats
) -> None:
    old = await chats.add("Eski", minutes=1)
    await chats.add("Yeni", minutes=2)

    response = await client.patch(f"{CONVERSATIONS}/{old}", json={"title": "  Gizli gezi  "})

    assert response.status_code == 200
    _assert_conversation(response.json())
    assert response.json()["title"] == "Gizli gezi"
    items = (await client.get(CONVERSATIONS)).json()["items"]
    assert [item["title"] for item in items] == ["Yeni", "Gizli gezi"]
    async with engine.connect() as connection:
        titles = (await connection.execute(select(conversations.c.title_encrypted))).scalars()
        assert all(b"Gizli" not in title for title in titles)


AUTO, MANUAL = ModelPreference("auto", None), ModelPreference("manual", MODEL)
OTHER_MODEL = uuid.uuid4()
MANUAL_OFFLINE = ModelPreference("manual", MODEL, web_search=False)


@pytest.mark.parametrize(
    ("before", "change", "after"),
    [
        (AUTO, {"selection_mode": "manual", "selected_model_id": str(MODEL)}, MANUAL),
        (MANUAL, {"selection_mode": "auto"}, AUTO),
        (MANUAL, {"selection_mode": "manual"}, MANUAL),
        (
            MANUAL,
            {"selected_model_id": str(OTHER_MODEL)},
            ModelPreference("manual", OTHER_MODEL),
        ),
        (MANUAL, {"title": "Başka"}, MANUAL),
        (AUTO, {"selected_model_id": None}, AUTO),
        (MANUAL, {"web_search": False}, MANUAL_OFFLINE),
        (MANUAL_OFFLINE, {"web_search": True}, MANUAL),
        # Model değişince arama tercihi kaybolmaz.
        (MANUAL_OFFLINE, {"selection_mode": "auto"}, replace(AUTO, web_search=False)),
    ],
)
async def test_model_secimi_ve_arama_tercihi_degisir(
    client: AsyncClient,
    chats: Chats,
    before: ModelPreference,
    change: dict[str, Any],
    after: ModelPreference,
) -> None:
    id_ = await chats.add("Sohbet", preference=before)

    response = await client.patch(f"{CONVERSATIONS}/{id_}", json=change)

    body = (await client.get(f"{CONVERSATIONS}/{id_}")).json()
    assert (response.status_code, response.json()) == (200, body)
    model_id = None if after.model_id is None else str(after.model_id)
    assert (body["selection_mode"], body["selected_model_id"]) == (after.mode, model_id)
    assert body["web_search"] is after.web_search


@pytest.mark.parametrize(
    ("before", "change"),
    [
        (AUTO, {"selection_mode": "manual"}),
        (AUTO, {"selected_model_id": str(MODEL)}),
        (MANUAL, {"selected_model_id": None}),
        (MANUAL, {"selection_mode": "auto", "selected_model_id": str(MODEL)}),
    ],
)
async def test_secim_ile_model_uyusmazsa_hicbir_sey_degismez(
    client: AsyncClient, chats: Chats, before: ModelPreference, change: dict[str, Any]
) -> None:
    path = f"{CONVERSATIONS}/{await chats.add('Sohbet', preference=before)}"
    original = (await client.get(path)).json()

    response = await client.patch(path, json=change | {"title": "Yeni başlık"})

    assert (response.status_code, response.json()["code"]) == (422, "model_required")
    assert (await client.get(path)).json() == original


@pytest.mark.parametrize(
    ("change", "field", "code"),
    [
        ({}, "body", "invalid"),
        ({"title": "   "}, "title", "too_short"),
        ({"title": "a" * 201}, "title", "too_long"),
        ({"title": None}, "title", "invalid_format"),
        ({"selection_mode": None}, "selection_mode", "invalid"),
        ({"web_search": None}, "web_search", "invalid_format"),
    ],
)
async def test_gecersiz_degisiklik_reddedilir(
    client: AsyncClient, chats: Chats, change: dict[str, Any], field: str, code: str
) -> None:
    response = await client.patch(f"{CONVERSATIONS}/{await chats.add('Sohbet')}", json=change)

    assert response.status_code == 422
    assert response.json()["errors"] == [{"field": field, "code": code}]


async def test_silinen_sohbet_kaybolur_ve_30_gun_sonra_temizlenir(
    client: AsyncClient, engine: AsyncEngine, chats: Chats
) -> None:
    id_ = await chats.add("Silinecek")
    await chats.add("Kalacak")

    responses = [await client.delete(f"{CONVERSATIONS}/{id_}") for _ in range(2)]

    assert [(response.status_code, response.content) for response in responses] == [(204, b"")] * 2
    assert (await client.get(f"{CONVERSATIONS}/{id_}")).status_code == 404
    assert (await client.get(f"{CONVERSATIONS}/{id_}/messages")).status_code == 404
    items = (await client.get(CONVERSATIONS)).json()["items"]
    assert [item["title"] for item in items] == ["Kalacak"]
    async with engine.connect() as connection:
        kept = conversations.c.purge_after - conversations.c.deleted_at
        query = select(kept).where(conversations.c.id == id_)
        assert (await connection.execute(query)).scalar_one() == timedelta(days=30)


async def test_tekrar_silmek_temizlik_zamanini_ertelemez(
    client: AsyncClient, engine: AsyncEngine, chats: Chats
) -> None:
    id_ = await chats.add("Silinecek")
    await chats.set(id_, deleted_at=NOON, purge_after=NOON + timedelta(days=30))

    assert (await client.delete(f"{CONVERSATIONS}/{id_}")).status_code == 204

    async with engine.connect() as connection:
        query = select(conversations.c.deleted_at).where(conversations.c.id == id_)
        assert (await connection.execute(query)).scalar_one() == NOON


async def test_silinen_sohbetin_yalnizca_acik_cevabi_durdurulur(
    client: AsyncClient, engine: AsyncEngine, chats: Chats, upstream: Upstream
) -> None:
    open_, other = await chats.add("Cevabı akan"), await chats.add("Başka")
    query = select(messages.c.id).where(
        messages.c.conversation_id == open_, messages.c.role == "assistant"
    )
    async with engine.connect() as connection:
        answer_id = (await connection.execute(query)).scalar_one()

    await client.delete(f"{CONVERSATIONS}/{open_}")

    assert upstream.cancelled == [f"/internal/completions/{answer_id}/cancel"]
    # Başka bir kopyanın üretici süreci durdurma isteğini bu alandan öğrenir.
    query = select(messages.c.id).where(messages.c.cancel_requested_at.is_not(None))
    async with engine.connect() as connection:
        assert (await connection.execute(query)).scalars().all() == [answer_id]
    assert (await client.get(f"{CONVERSATIONS}/{other}")).status_code == 200


async def test_silinen_ve_baskasinin_sohbeti_degistirilemez(
    client: AsyncClient, chats: Chats
) -> None:
    deleted = await chats.add("Silinen")
    await chats.delete(deleted)
    other = await chats.add("Başkasının", workspace_id=OTHER_WORKSPACE)

    for id_ in (deleted, other, uuid.uuid4()):
        response = await client.patch(f"{CONVERSATIONS}/{id_}", json={"title": "Yeni"})
        assert (response.status_code, response.json()["code"]) == (404, "not_found")
    for id_ in (other, uuid.uuid4()):
        response = await client.delete(f"{CONVERSATIONS}/{id_}")
        assert (response.status_code, response.json()["code"]) == (404, "not_found")


SEARCH = f"{CONVERSATIONS}/search"


async def test_arama_basliklari_harf_farkina_bakmadan_bulur(
    client: AsyncClient, chats: Chats
) -> None:
    await chats.add("İSTANBUL gezisi", minutes=1)
    await chats.add("istanbul'da hafta sonu", minutes=2)
    await chats.add("İzmir gezisi", minutes=3)

    body = (await client.post(SEARCH, json={"query": " Istanbul "})).json()

    titles = [item["title"] for item in body["items"]]
    assert titles == ["istanbul'da hafta sonu", "İSTANBUL gezisi"]
    assert body["has_more"] is False
    for item in body["items"]:
        _assert_conversation(item)


async def test_arama_yalnizca_bu_alanin_silinmemis_sohbetlerine_bakar(
    client: AsyncClient, chats: Chats
) -> None:
    await chats.add("Misafir odası")
    await chats.delete(await chats.add("Misafir silinen"))
    await chats.add("Misafir başkasının", workspace_id=OTHER_WORKSPACE)
    await chats.add_trial()

    body = (await client.post(SEARCH, json={"query": "misafir"})).json()

    assert [item["title"] for item in body["items"]] == ["Misafir odası"]
    other = f"/v1/workspaces/{OTHER_WORKSPACE}/conversations/search"
    assert (await client.post(other, json={"query": "misafir"})).status_code == 404


async def test_arama_ilk_gruptan_sonrasina_da_bakar_ve_elli_sonucta_durur(
    client: AsyncClient, chats: Chats
) -> None:
    await chats.add("Aranan eski", minutes=-1)
    await chats.add_many("Başka", 150)
    await chats.add_many("Dolu", 50)

    old = (await client.post(SEARCH, json={"query": "aranan"})).json()
    exact = (await client.post(SEARCH, json={"query": "dolu"})).json()
    await chats.add("Dolu bir tane daha")
    over = (await client.post(SEARCH, json={"query": "dolu"})).json()

    assert [item["title"] for item in old["items"]] == ["Aranan eski"]
    assert (len(exact["items"]), exact["has_more"]) == (50, False)
    assert (len(over["items"]), over["has_more"]) == (50, True)


async def test_bakilmayan_baslik_kalinca_devami_oldugu_soylenir(
    client: AsyncClient, chats: Chats, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(manage_conversations, "MAX_SCANNED", 2)
    await chats.add("Aranan eski", minutes=1)
    await chats.add("Yeni", minutes=2)
    await chats.add("Aranan yeni", minutes=3)

    body = (await client.post(SEARCH, json={"query": "aranan"})).json()

    assert [item["title"] for item in body["items"]] == ["Aranan yeni"]
    assert body["has_more"] is True


async def test_cozulemeyen_baslik_aramayi_durdurmaz(
    client: AsyncClient, chats: Chats, caplog: pytest.LogCaptureFixture
) -> None:
    await chats.add("Aranan", minutes=1)
    broken = await chats.add("Aranan bozuk", minutes=2)
    await chats.set(broken, title_encrypted=b"x" * 40)

    response = await client.post(SEARCH, json={"query": "aranan"})

    assert [item["title"] for item in response.json()["items"]] == ["Aranan"]
    (record,) = [r for r in caplog.records if r.message == "conversation.title_unreadable"]
    assert record.__dict__["id"] == str(broken)


async def test_aranan_metin_loglara_ve_hataya_yazilmaz(
    client: AsyncClient, chats: Chats, caplog: pytest.LogCaptureFixture
) -> None:
    secret = "gizlikelime"
    with caplog.at_level(logging.DEBUG):
        found = await client.post(SEARCH, json={"query": secret})
        refused = await client.post(SEARCH, json={"query": secret * 20})

    assert (found.status_code, refused.status_code) == (200, 422)
    assert secret not in refused.text
    assert not [r for r in caplog.records if secret in f"{r.getMessage()} {r.__dict__}"]


@pytest.mark.parametrize("query", ["", "   ", None])
async def test_bos_arama_kabul_edilmez(client: AsyncClient, query: str | None) -> None:
    assert (await client.post(SEARCH, json={"query": query})).status_code == 422


async def test_aranacak_harf_kalmazsa_sonuc_bostur(client: AsyncClient, chats: Chats) -> None:
    await chats.add("Gezi")
    body = (await client.post(SEARCH, json={"query": "\u0301"})).json()
    assert body == {"items": [], "has_more": False}


async def test_cok_sik_arayan_kullanici_bekletilir(
    settings: ChatApiSettings, engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(search_limit, "SEARCHES_PER_MINUTE", 1)
    app = create_app(settings)
    user = User(uuid.uuid4(), frozenset({WORKSPACE}), frozenset())
    app.dependency_overrides[current_user] = lambda: user
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://chat") as client,
    ):
        assert (await client.post(SEARCH, json={"query": "a"})).status_code == 200
        refused = await client.post(SEARCH, json={"query": "a"})

    assert (refused.status_code, refused.json()["code"]) == (429, "rate_limited")
    assert 50 <= int(refused.headers["retry-after"]) <= 60
