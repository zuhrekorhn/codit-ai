"""Sohbet açma ve mesaj gönderme uçları. Veritabanı gerçek, Keycloak ve model sahte."""

import asyncio
import json
import socket
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
import uvicorn
from chat_contract import assert_matches
from codit_platform.auth import User, current_user
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient, Response
from pydantic import SecretStr, ValidationError
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.application.answer_producer import ProducerLimits
from chat_service.config import ChatApiSettings
from chat_service.main import create_app

pytestmark = pytest.mark.anyio
CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "openapi" / "chat.yaml"
WORKSPACE, MODEL = uuid.uuid4(), uuid.uuid4()
CONVERSATIONS = f"/v1/workspaces/{WORKSPACE}/conversations"
HELLO = {"content": [{"type": "text", "text": "Merhaba"}]}
SELECTION = {
    "selection_mode": "auto",
    "requested_model_id": None,
    "primary_model_id": str(MODEL),
    "fallback_model_id": None,
    "task_type": None,
    "classifier_version": "none",
}
RESULT = {
    "model_id": str(MODEL),
    "fallback_from_model_id": None,
    "cost": 2,
    "usage_estimated": False,
    "system_prompt_version": "v1",
    "input_per_mtok": 300,
    "output_per_mtok": 1500,
}
DONE = RESULT | {
    "finish_reason": "stop",
    "input_tokens": 12,
    "output_tokens": 7,
    "cached_input_tokens": 0,
    "cache_write_tokens": 0,
    "cache_read_per_mtok": None,
    "cache_write_per_mtok": None,
    "latency_ms": 840,
}
STOPPED = DONE | {"finish_reason": "cancelled", "usage_estimated": True}
RESERVED = {"reservation_id": str(uuid.uuid4()), "expires_at": "2026-12-19T12:15:00Z"}
FAILED = RESULT | {"code": "provider_error", "input_tokens": None, "output_tokens": None}

# Ayardaki zorunlu onaylar (conftest.py).
CONSENTS = frozenset({"terms:v2", "privacy_notice:v1"})


class Upstream:
    """Keycloak ile model'in yerine geçer. gate verilirse cevap ilk parçadan sonra onu bekler."""

    def __init__(self) -> None:
        self.gate: asyncio.Event | None = None
        self.estimate = Response(
            200, json={"estimated_cost": 900, "max_output_tokens": 4096, "selection": SELECTION}
        )
        self.result: tuple[str, dict[str, Any]] = ("done", DONE)
        # İçerik denetiminin cevabı (#368). Varsayılanı serbest.
        self.moderation = Response(200, json={"is_allowed": True, "checked_topics": ["hate"]})
        self.searches: list[str] = []
        self.wanted_search: list[bool] = []
        self.paths: list[str] = []
        self.messages: list[Any] = []
        # Mesaja eklenebilen görseller.
        self.files: list[dict[str, Any]] = []
        self.authorization: str | None = None
        self.cancel_status = 202
        # billing'in sırayla vereceği rezerv cevapları. Sonuncusu hep tekrarlanır.
        self.billing: list[tuple[int, dict[str, Any], dict[str, str]]] = [(200, RESERVED, {})]
        self.reservations: list[tuple[str, dict[str, Any]]] = []

    async def __call__(self, request: httpx2.Request) -> Response:
        if request.url.path == "/internal/spending-limits/today":
            return Response(200, json={"is_total_full": False, "is_free_full": False})
        if request.url.host == "billing":
            return self._billing(request)
        if request.url.host == "media-jobs":
            return self._media_jobs(request.url.path)
        if request.url.host != "model":
            return Response(200, json={"access_token": "servis-token", "expires_in": 300})
        if (asked := self._asked_before_answer(request.url.path)) is not None:
            return asked
        self.paths.append(request.url.path)
        self.messages.append(json.loads(request.content or b"{}").get("messages"))
        self.authorization = request.headers.get("authorization")
        if request.url.path.endswith("/estimate"):
            body = json.loads(request.content)
            max_cost = body["max_cost"]
            self.wanted_search.append(body["web_search"])
            if max_cost is not None:
                short = {"estimated_cost": max_cost, "max_output_tokens": 1500}
                return Response(200, json=short | {"selection": SELECTION})
            # Aynı cevap nesnesi iki istekte kullanılamaz.
            return Response(self.estimate.status_code, content=self.estimate.content)
        if request.url.path.endswith("/cancel"):
            if self.cancel_status == 202 and self.gate is not None:
                self.result = ("done", STOPPED)
                self.gate.set()
            return Response(self.cancel_status)
        return Response(200, content=self._stream())

    def _asked_before_answer(self, path: str) -> Response | None:
        """Cevap istenmeden önce model'e sorulan iki kontrol: yönlendirme ve içerik denetimi.

        İkisi de paths ve messages listelerine girmiyor, testler oralarda cevabın kendi
        isteklerini sayıyor.
        """
        if path.endswith("/route"):
            return Response(200, json={"drawing": None})
        if path == "/internal/moderation-checks":
            # Aynı cevap nesnesi iki istekte kullanılamaz.
            return Response(self.moderation.status_code, content=self.moderation.content)
        return None

    def _billing(self, request: httpx2.Request) -> Response:
        self.reservations.append((request.url.path, json.loads(request.content)))
        if request.url.path.endswith("/cancel"):
            return Response(204)
        answers = self.billing
        status_code, body, headers = answers.pop(0) if len(answers) > 1 else answers[0]
        return Response(status_code, json=body, headers=headers)

    def _media_jobs(self, path: str) -> Response:
        if path == "/internal/files/check":
            return Response(200, json={"items": self.files})
        return Response(200, content=b"PNG", headers={"Content-Type": "image/png"})

    async def _stream(self) -> AsyncIterator[bytes]:
        for status in self.searches:
            yield _sse("search", {"status": status})
        yield _sse("delta", {"text": "Mer"})
        if self.gate is not None:
            await self.gate.wait()
        if self.result[1] is not STOPPED:
            yield _sse("delta", {"text": "haba"})
        yield _sse(*self.result)

    @property
    def completions(self) -> int:
        return self.paths.count("/internal/completions")


def _sse(name: str, data: dict[str, Any]) -> bytes:
    return f"event: {name}\ndata: {json.dumps(data)}\n\n".encode()


@pytest.fixture
def upstream() -> Upstream:
    return Upstream()


@pytest.fixture
def app(settings: ChatApiSettings, upstream: Upstream) -> FastAPI:
    limits = ProducerLimits(max_answers=2, shutdown_grace=0.05)
    app = create_app(settings, transport=httpx2.MockTransport(upstream), limits=limits)
    app.dependency_overrides[current_user] = lambda: User(
        uuid.uuid4(), frozenset({WORKSPACE}), frozenset(), CONSENTS
    )
    return app


@pytest.fixture
async def client(app: FastAPI, engine: AsyncEngine) -> AsyncIterator[AsyncClient]:
    """Akışı bitene kadar bekleyen istemci. engine tabloları açar."""
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://chat") as client,
    ):
        yield client


@pytest.fixture
async def server(app: FastAPI, engine: AsyncEngine) -> AsyncIterator[AsyncClient]:
    """Gerçek bir uvicorn sunucusuna giden istemci. Bağlantıyı yarıda kesmek için gerekir."""
    with socket.create_server(("127.0.0.1", 0)) as listening:
        server = uvicorn.Server(uvicorn.Config(app, log_config=None, timeout_graceful_shutdown=1))
        serving = asyncio.create_task(server.serve([listening]))
        url = f"http://127.0.0.1:{listening.getsockname()[1]}"
        async with AsyncClient(base_url=url) as client:
            yield client
        server.should_exit = True
        await serving


def _key(value: uuid.UUID | None = None) -> dict[str, str]:
    return {"Idempotency-Key": str(value or uuid.uuid4())}


def _events(text: str) -> list[tuple[str, dict[str, Any]]]:
    events = []
    for block in text.strip().split("\n\n"):
        name, data = block.split("\n")
        events.append((name.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


async def _first_delta(lines: AsyncIterator[str]) -> dict[str, Any]:
    """İlk metin parçasına kadar okur, meta olayının içeriğini döner."""
    meta: dict[str, Any] = {}
    async for line in lines:
        if line.startswith("data: ") and not meta:
            meta = json.loads(line.removeprefix("data: "))
        elif line == "event: delta":
            return meta
    raise AssertionError("akış metin gelmeden bitti")


async def test_sohbet_acilir_ve_cevap_akar(client: AsyncClient, upstream: Upstream) -> None:
    response = await client.post(CONVERSATIONS, json=HELLO, headers=_key())

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = _events(response.text)
    assert [name for name, _ in events] == ["meta", "delta", "delta", "done"]
    for (_, data), schema in zip(
        events, ["StreamMeta", "StreamDelta", "StreamDelta", "StreamDone"], strict=True
    ):
        assert_matches(schema, data)
    assert upstream.authorization == "Bearer servis-token"

    meta = events[0][1]
    messages = (await client.get(f"{CONVERSATIONS}/{meta['conversation_id']}/messages")).json()[
        "items"
    ]
    assert [(m["id"], m["content"][0]["text"]) for m in messages] == [
        (meta["message_id"], "Merhaba"),
        (meta["user_message_id"], "Merhaba"),
    ]


async def test_arama_durumu_ve_kaynaklar_tarayiciya_gider_ve_mesajda_kalir(
    client: AsyncClient, upstream: Upstream
) -> None:
    sources = [{"url": "https://www.tcmb.gov.tr/kurlar", "title": "Kurlar"}]
    spent = {"web_search_calls": 1, "web_search_cost": 1, "web_search_per_call": 1}
    upstream.searches = ["started", "done"]
    upstream.result = ("done", DONE | spent | {"sources": sources})

    events = _events((await client.post(CONVERSATIONS, json=HELLO, headers=_key())).text)

    assert [data for name, data in events if name == "search"] == [
        {"status": "started"},
        {"status": "done"},
    ]
    assert_matches("StreamSearch", events[1][1])
    meta, done = events[0][1], events[-1][1]
    assert_matches("StreamDone", done)
    assert done["web_search"] == {"sources": sources}
    path = f"{CONVERSATIONS}/{meta['conversation_id']}/messages"
    answer, question = (await client.get(path)).json()["items"]
    assert_matches("Message", answer)
    assert (answer["web_search"], question["web_search"]) == ({"sources": sources}, None)


async def test_kapatilan_arama_sohbette_hatirlanir_ve_nedeni_meta_olayindadir(
    client: AsyncClient, upstream: Upstream
) -> None:
    estimate = {"estimated_cost": 900, "max_output_tokens": 4096, "selection": SELECTION}
    upstream.estimate = Response(200, json=estimate | {"web_search_off": "model"})
    off = HELLO | {"web_search": False}

    first = _events((await client.post(CONVERSATIONS, json=HELLO, headers=_key())).text)[0][1]
    second = _events((await client.post(CONVERSATIONS, json=off, headers=_key())).text)[0][1]
    path = f"{CONVERSATIONS}/{second['conversation_id']}"
    await client.post(f"{path}/messages", json=HELLO, headers=_key())

    assert_matches("StreamMeta", first)
    assert first["web_search_off"] == "model"
    assert upstream.wanted_search == [True, False, False]
    assert (await client.get(path)).json()["web_search"] is False


async def test_var_olan_sohbete_mesaj_eklenir(client: AsyncClient) -> None:
    first = _events((await client.post(CONVERSATIONS, json=HELLO, headers=_key())).text)[0][1]

    path = f"{CONVERSATIONS}/{first['conversation_id']}/messages"
    response = await client.post(path, json=HELLO, headers=_key())

    meta = _events(response.text)[0][1]
    assert (meta["conversation_id"], meta["seq"]) == (first["conversation_id"], 2)


async def test_yaridaki_hata_error_olayidir(client: AsyncClient, upstream: Upstream) -> None:
    upstream.result = ("error", FAILED)

    events = _events((await client.post(CONVERSATIONS, json=HELLO, headers=_key())).text)

    name, data = events[-1]
    assert_matches("StreamError", data)
    assert (name, data["code"]) == ("error", "provider_error")


async def test_tekrarlanan_istek_biten_mesaji_json_alir(
    client: AsyncClient, upstream: Upstream
) -> None:
    key = _key()
    first = _events((await client.post(CONVERSATIONS, json=HELLO, headers=key)).text)

    again = await client.post(CONVERSATIONS, json=HELLO, headers=key)

    assert (again.status_code, again.headers["content-type"]) == (200, "application/json")
    assert_matches("Message", again.json())
    assert again.json()["id"] == first[0][1]["message_id"]
    assert upstream.completions == 1


async def test_ayni_anahtar_baska_istekle_kullanilamaz(client: AsyncClient) -> None:
    key = _key()
    await client.post(CONVERSATIONS, json=HELLO, headers=key)

    other = {"content": [{"type": "text", "text": "Başka"}]}
    response = await client.post(CONVERSATIONS, json=other, headers=key)

    assert (response.status_code, response.json()["code"]) == (422, "idempotency_key_reused")


@pytest.mark.parametrize(
    ("content", "field", "code"),
    [
        ([], "content", "empty"),
        ([{"type": "text", "text": "  "}], "content[0].text", "empty"),
        ([{"type": "text", "text": "a"}] * 21, "content", "too_many_parts"),
        (
            [{"type": "text", "text": "a"}, {"type": "audio", "file_id": "f-1"}],
            "content[1].type",
            "unsupported_content_type",
        ),
        ([{"type": "text"}], "content[0].text", "required"),
        ([{"type": "image"}], "content[0].file_id", "required"),
        (
            [{"type": "image", "file_id": str(uuid.uuid4())} for _ in range(6)],
            "content",
            "too_many_images",
        ),
    ],
)
async def test_gecersiz_icerik_hangi_alanin_bozuk_oldugunu_soyler(
    client: AsyncClient, upstream: Upstream, content: Any, field: str, code: str
) -> None:
    response = await client.post(CONVERSATIONS, json={"content": content}, headers=_key())

    assert response.status_code == 422
    assert response.json()["errors"] == [{"field": field, "code": code}]
    assert upstream.paths == []


async def test_uzun_icerikte_izin_verilen_karakter_de_yazar(
    client: AsyncClient, upstream: Upstream
) -> None:
    content = [{"type": "text", "text": "a" * 100_001}]

    response = await client.post(CONVERSATIONS, json={"content": content}, headers=_key())

    assert response.status_code == 422
    assert response.json()["errors"] == [{"field": "content", "code": "too_long", "limit": 100_000}]
    assert upstream.paths == []


@pytest.mark.parametrize(
    "selection",
    [{"selection_mode": "manual"}, {"selected_model_id": str(MODEL)}],
    ids=["elle-ama-modelsiz", "otomatik-ama-modelli"],
)
async def test_secim_ile_model_uyusmali(client: AsyncClient, selection: dict[str, str]) -> None:
    response = await client.post(CONVERSATIONS, json=HELLO | selection, headers=_key())

    assert (response.status_code, response.json()["code"]) == (422, "model_required")


@pytest.mark.parametrize("code", ["model_not_available", "context_too_long"])
async def test_modelin_reddi_akistan_once_doner(
    client: AsyncClient, upstream: Upstream, code: str
) -> None:
    upstream.estimate = Response(422, json={"code": code})

    response = await client.post(CONVERSATIONS, json=HELLO, headers=_key())

    assert (response.status_code, response.json()["code"]) == (422, code)


async def test_anahtarsiz_istek_ve_olmayan_sohbet_reddedilir(client: AsyncClient) -> None:
    without_key = await client.post(CONVERSATIONS, json=HELLO)
    missing = f"{CONVERSATIONS}/{uuid.uuid4()}/messages"
    other = f"/v1/workspaces/{uuid.uuid4()}/conversations"

    assert without_key.status_code == 422
    for path in (missing, other):
        response = await client.post(path, json=HELLO, headers=_key())
        assert (response.status_code, response.json()["code"]) == (404, "not_found")


async def test_tarayici_kopsa_da_cevap_kaydedilir(server: AsyncClient, upstream: Upstream) -> None:
    upstream.gate = asyncio.Event()
    async with server.stream("POST", CONVERSATIONS, json=HELLO, headers=_key()) as response:
        meta = await _first_delta(response.aiter_lines())
    path = f"/v1/workspaces/{WORKSPACE}/messages/{meta['message_id']}"
    assert (await server.get(path)).json()["status"] == "streaming"

    upstream.gate.set()

    for _ in range(500):
        message = (await server.get(path)).json()
        if message["completed_at"] is not None:
            break
        await asyncio.sleep(0.02)
    assert (message["status"], message["content"][0]["text"]) == ("completed", "Merhaba")


async def test_cevap_akarken_gelen_istekler_409_alir(
    server: AsyncClient, upstream: Upstream
) -> None:
    upstream.gate = asyncio.Event()
    key = _key()
    async with server.stream("POST", CONVERSATIONS, json=HELLO, headers=key) as response:
        meta = await _first_delta(response.aiter_lines())
        again = await server.post(CONVERSATIONS, json=HELLO, headers=key)
        path = f"{CONVERSATIONS}/{meta['conversation_id']}/messages"
        next_message = await server.post(path, json=HELLO, headers=_key())
        upstream.gate.set()

    for refused, code in ((again, "request_in_progress"), (next_message, "answer_in_progress")):
        assert (refused.status_code, refused.json()["code"]) == (409, code)
        assert refused.json()["message_id"] == meta["message_id"]


async def test_sinir_doluysa_503_doner(server: AsyncClient, upstream: Upstream) -> None:
    upstream.gate = asyncio.Event()
    async with (
        server.stream("POST", CONVERSATIONS, json=HELLO, headers=_key()) as first,
        server.stream("POST", CONVERSATIONS, json=HELLO, headers=_key()) as second,
    ):
        await _first_delta(first.aiter_lines())
        await _first_delta(second.aiter_lines())
        response = await server.post(CONVERSATIONS, json=HELLO, headers=_key())
        upstream.gate.set()

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")


async def test_cevap_siniri_ayardan_gelir(
    settings: ChatApiSettings,
    upstream: Upstream,
    engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CHAT_MAX_ANSWERS", "1")
    limited = ChatApiSettings(_env_file=None)
    app = create_app(limited, transport=httpx2.MockTransport(upstream))
    app.dependency_overrides[current_user] = lambda: User(
        uuid.uuid4(), frozenset({WORKSPACE}), frozenset(), CONSENTS
    )
    upstream.gate = asyncio.Event()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://chat") as client,
    ):
        requests = [
            asyncio.create_task(client.post(CONVERSATIONS, json=HELLO, headers=_key()))
            for _ in range(2)
        ]
        # Biri yeri alır ve kapının açılmasını bekler, diğeri hemen geri çevrilir.
        await asyncio.wait(requests, timeout=5, return_when=asyncio.FIRST_COMPLETED)
        upstream.gate.set()
        statuses = [response.status_code for response in await asyncio.gather(*requests)]

    assert sorted(statuses) == [200, 503]


async def test_akan_cevap_durdurulur(server: AsyncClient, upstream: Upstream) -> None:
    upstream.gate = asyncio.Event()
    async with server.stream("POST", CONVERSATIONS, json=HELLO, headers=_key()) as response:
        lines = response.aiter_lines()
        meta = await _first_delta(lines)
        path = f"/v1/workspaces/{WORKSPACE}/messages/{meta['message_id']}"
        stopped = await server.post(f"{path}/cancel")
        rest = [line async for line in lines]

    # Sonucu cevabı üreten görev yazar. İstek o sırada bitmişse uç 200 döner.
    assert stopped.status_code == (202 if stopped.json()["completed_at"] is None else 200)
    assert_matches("Message", stopped.json())
    done = json.loads(next(line for line in reversed(rest) if line).removeprefix("data: "))
    assert_matches("StreamDone", done)
    assert (done["status"], done["finish_reason"]) == ("cancelled", "cancelled")
    message = (await server.get(path)).json()
    assert (message["status"], message["content"][0]["text"]) == ("cancelled", "Mer")
    assert upstream.paths[-1] == f"/internal/completions/{meta['message_id']}/cancel"


async def test_model_durduramazsa_cevap_sonuna_kadar_gelir(
    server: AsyncClient, upstream: Upstream
) -> None:
    upstream.gate, upstream.cancel_status = asyncio.Event(), 503
    async with server.stream("POST", CONVERSATIONS, json=HELLO, headers=_key()) as response:
        lines = response.aiter_lines()
        meta = await _first_delta(lines)
        path = f"/v1/workspaces/{WORKSPACE}/messages/{meta['message_id']}"
        stopped = await server.post(f"{path}/cancel")
        upstream.gate.set()
        _ = [line async for line in lines]

    assert (stopped.status_code, stopped.json()["status"]) == (202, "streaming")
    assert stopped.json()["content"] is None
    message = (await server.get(path)).json()
    assert (message["status"], message["content"][0]["text"]) == ("completed", "Merhaba")


async def test_bitmis_cevabi_durdurmak_son_halini_doner(
    client: AsyncClient, upstream: Upstream
) -> None:
    events = _events((await client.post(CONVERSATIONS, json=HELLO, headers=_key())).text)
    message_id = events[0][1]["message_id"]

    response = await client.post(f"/v1/workspaces/{WORKSPACE}/messages/{message_id}/cancel")

    assert (response.status_code, response.json()["status"]) == (200, "completed")
    assert_matches("Message", response.json())
    assert not any(path.endswith("/cancel") for path in upstream.paths)


async def test_sohbet_silinince_akan_cevap_durur(server: AsyncClient, upstream: Upstream) -> None:
    upstream.gate = asyncio.Event()
    async with server.stream("POST", CONVERSATIONS, json=HELLO, headers=_key()) as response:
        lines = response.aiter_lines()
        meta = await _first_delta(lines)
        deleted = await server.delete(f"{CONVERSATIONS}/{meta['conversation_id']}")
        rest = [line async for line in lines]

    assert deleted.status_code == 204
    done = json.loads(next(line for line in reversed(rest) if line).removeprefix("data: "))
    assert done["status"] == "cancelled"
    message = await server.get(f"/v1/workspaces/{WORKSPACE}/messages/{meta['message_id']}")
    assert message.status_code == 404


async def test_cevaplari_bitmis_sohbet_silinince_durdurma_istenmez(
    client: AsyncClient, upstream: Upstream
) -> None:
    first = _events((await client.post(CONVERSATIONS, json=HELLO, headers=_key())).text)[0][1]
    path = f"{CONVERSATIONS}/{first['conversation_id']}"
    await client.post(f"{path}/messages", json=HELLO, headers=_key())

    assert (await client.delete(path)).status_code == 204

    assert not any(path.endswith("/cancel") for path in upstream.paths)


async def test_olmayan_mesaj_durdurulamaz(client: AsyncClient) -> None:
    events = _events((await client.post(CONVERSATIONS, json=HELLO, headers=_key())).text)
    message_id = events[0][1]["message_id"]

    for workspace, message in ((WORKSPACE, uuid.uuid4()), (uuid.uuid4(), message_id)):
        response = await client.post(f"/v1/workspaces/{workspace}/messages/{message}/cancel")
        assert (response.status_code, response.json()["code"]) == (404, "not_found")


async def test_cevap_yeniden_uretilir(client: AsyncClient, upstream: Upstream) -> None:
    first = _events((await client.post(CONVERSATIONS, json=HELLO, headers=_key())).text)[0][1]
    key = _key()

    response = await client.post(_regenerate(first["message_id"]), headers=key)

    assert response.headers["content-type"].startswith("text/event-stream")
    events = _events(response.text)
    assert [name for name, _ in events] == ["meta", "delta", "delta", "done"]
    meta = events[0][1]
    assert_matches("StreamMeta", meta)
    assert (meta["user_message_id"], meta["seq"], meta["variant"]) == (None, 1, 2)
    path = f"{CONVERSATIONS}/{first['conversation_id']}/messages"
    answer = (await client.get(path)).json()["items"][0]
    assert (answer["id"], answer["variant_count"]) == (meta["message_id"], 2)

    again = await client.post(_regenerate(first["message_id"]), headers=key)
    assert (again.status_code, again.json()["id"]) == (200, meta["message_id"])
    assert upstream.completions == 2


async def test_yeniden_uretme_anahtari_baska_mesajla_kullanilamaz(client: AsyncClient) -> None:
    first = _events((await client.post(CONVERSATIONS, json=HELLO, headers=_key())).text)[0][1]
    second = _events((await client.post(CONVERSATIONS, json=HELLO, headers=_key())).text)[0][1]
    key = _key()
    await client.post(_regenerate(first["message_id"]), headers=key)

    response = await client.post(_regenerate(second["message_id"]), headers=key)

    assert (response.status_code, response.json()["code"]) == (422, "idempotency_key_reused")


async def test_eski_siranin_cevabi_ve_olmayan_mesaj_yeniden_uretilemez(
    client: AsyncClient,
) -> None:
    first = _events((await client.post(CONVERSATIONS, json=HELLO, headers=_key())).text)[0][1]
    path = f"{CONVERSATIONS}/{first['conversation_id']}/messages"
    await client.post(path, json=HELLO, headers=_key())

    old = await client.post(_regenerate(first["message_id"]), headers=_key())
    missing = await client.post(_regenerate(str(uuid.uuid4())), headers=_key())

    assert (old.status_code, old.json()["code"]) == (409, "cannot_regenerate")
    assert old.json()["message_id"] == first["message_id"]
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found")


def _regenerate(message_id: str) -> str:
    return f"/v1/workspaces/{WORKSPACE}/messages/{message_id}/regenerate"


async def test_hiz_siniri_asilinca_429_ve_bekleme_suresi_doner(
    settings: ChatApiSettings, upstream: Upstream, engine: AsyncEngine
) -> None:
    app = create_app(
        settings.model_copy(update={"answers_per_minute": 2}),
        transport=httpx2.MockTransport(upstream),
    )
    user = User(uuid.uuid4(), frozenset({WORKSPACE}), frozenset(), CONSENTS)
    app.dependency_overrides[current_user] = lambda: user
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://chat") as client,
    ):
        meta = _events((await client.post(CONVERSATIONS, json=HELLO, headers=_key())).text)[0][1]
        regenerate = f"/v1/workspaces/{WORKSPACE}/messages/{meta['message_id']}/regenerate"
        assert (await client.post(regenerate, headers=_key())).status_code == 200

        messages = f"{CONVERSATIONS}/{meta['conversation_id']}/messages"
        refused = await client.post(messages, json=HELLO, headers=_key())

    assert (refused.status_code, refused.json()["code"]) == (429, "rate_limited")
    assert 50 <= int(refused.headers["retry-after"]) <= 60
    assert upstream.completions == 2


async def test_sayaca_ulasilamazsa_soru_kaydedilmez(
    settings: ChatApiSettings, upstream: Upstream, engine: AsyncEngine
) -> None:
    app = create_app(
        settings.model_copy(update={"redis_url": SecretStr("redis://127.0.0.1:1")}),
        transport=httpx2.MockTransport(upstream),
    )
    user = User(uuid.uuid4(), frozenset({WORKSPACE}), frozenset(), CONSENTS)
    app.dependency_overrides[current_user] = lambda: user
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app), base_url="http://chat") as client,
    ):
        refused = await client.post(CONVERSATIONS, json=HELLO, headers=_key())
        saved = (await client.get(CONVERSATIONS)).json()["items"]

    assert (refused.status_code, refused.json()["code"]) == (503, "service_unavailable")
    assert (saved, upstream.paths) == ([], [])


@pytest.mark.parametrize(
    "consents",
    [
        frozenset(),
        frozenset({"terms:v2"}),
        # Sözleşmenin eski sürümünü onaylamış.
        frozenset({"terms:v1", "privacy_notice:v1"}),
    ],
)
async def test_zorunlu_onayi_eksik_kullanici_cevap_isteyemez(
    app: FastAPI, client: AsyncClient, upstream: Upstream, consents: frozenset[str]
) -> None:
    meta = _events((await client.post(CONVERSATIONS, json=HELLO, headers=_key())).text)[0][1]
    conversation = f"{CONVERSATIONS}/{meta['conversation_id']}"
    asked = list(upstream.paths)
    user = User(uuid.uuid4(), frozenset({WORKSPACE}), frozenset(), consents)
    app.dependency_overrides[current_user] = lambda: user

    refused = [
        await client.post(CONVERSATIONS, json=HELLO, headers=_key()),
        await client.post(f"{conversation}/messages", json=HELLO, headers=_key()),
        await client.post(_regenerate(meta["message_id"]), headers=_key()),
    ]

    assert [(r.status_code, r.json()["code"]) for r in refused] == [(403, "consent_required")] * 3
    assert upstream.paths == asked
    assert len((await client.get(CONVERSATIONS)).json()["items"]) == 1
    assert len((await client.get(f"{conversation}/messages")).json()["items"]) == 2


async def test_onaysiz_kullanici_kendi_verisine_ulasir(app: FastAPI, client: AsyncClient) -> None:
    meta = _events((await client.post(CONVERSATIONS, json=HELLO, headers=_key())).text)[0][1]
    conversation = f"{CONVERSATIONS}/{meta['conversation_id']}"
    message = f"/v1/workspaces/{WORKSPACE}/messages/{meta['message_id']}"
    user = User(uuid.uuid4(), frozenset({WORKSPACE}), frozenset())
    app.dependency_overrides[current_user] = lambda: user

    responses = [
        await client.get(CONVERSATIONS),
        await client.get(f"{conversation}/messages"),
        await client.get(message),
        await client.post(f"{message}/cancel"),
        await client.patch(conversation, json={"title": "Yeni ad"}),
        await client.delete(conversation),
    ]

    assert all(response.status_code != 403 for response in responses)
    assert responses[-1].status_code == 204


async def test_baskasinin_alani_onaysiz_kullaniciya_da_404(
    app: FastAPI, client: AsyncClient
) -> None:
    user = User(uuid.uuid4(), frozenset({uuid.uuid4()}), frozenset())
    app.dependency_overrides[current_user] = lambda: user

    response = await client.post(CONVERSATIONS, json=HELLO, headers=_key())

    assert (response.status_code, response.json()["code"]) == (404, "not_found")


@pytest.mark.parametrize("value", [None, "", "terms", "terms:", ":v1"])
def test_onay_ayari_bos_ya_da_yanlissa_servis_acilmaz(
    settings: ChatApiSettings, monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv("REQUIRED_CONSENTS")
    else:
        monkeypatch.setenv("REQUIRED_CONSENTS", value)

    with pytest.raises(ValidationError, match="REQUIRED_CONSENTS"):
        ChatApiSettings(_env_file=None)


async def test_cevaptan_once_kredi_ayrilir(client: AsyncClient, upstream: Upstream) -> None:
    meta = _events((await client.post(CONVERSATIONS, json=HELLO, headers=_key())).text)[0][1]

    assert upstream.reservations == [
        (
            "/internal/reservations",
            {
                "source": "chat",
                "ref_id": meta["message_id"],
                "workspace_id": str(WORKSPACE),
                "trial_session_id": None,
                "kind": None,
                "estimated_cost": 900,
                "max_duration_seconds": 300,
            },
        )
    ]
    assert meta["shortened_by_credit"] is False


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ((402, {"code": "insufficient_credit", "available_cost": 0}), (402, "insufficient_credit")),
        (
            (429, {"code": "free_daily_limit_reached", "available_cost": None}),
            (429, "free_daily_limit_reached"),
        ),
        ((409, {"code": "workspace_closed"}), (401, "unauthenticated")),
        ((409, {"code": "reservation_conflict"}), (503, "service_unavailable")),
        ((403, {"code": "forbidden"}), (503, "service_unavailable")),
        ((500, {"code": "internal_error"}), (503, "service_unavailable")),
        ((503, {"code": "service_unavailable"}), (503, "service_unavailable")),
    ],
)
async def test_kredi_ayrilamazsa_modele_gidilmez(
    client: AsyncClient,
    upstream: Upstream,
    answer: tuple[int, dict[str, Any]],
    expected: tuple[int, str],
) -> None:
    upstream.billing = [(*answer, {"Retry-After": "60"})]

    response = await client.post(CONVERSATIONS, json=HELLO, headers=_key())

    assert (response.status_code, response.json()["code"]) == expected
    if response.status_code == 429:
        assert response.headers["retry-after"] == "60"
    assert upstream.completions == 0
    assert (await client.get(CONVERSATIONS)).json()["items"] == []


async def test_kisaltilan_cevap_meta_olayinda_soylenir(
    client: AsyncClient, upstream: Upstream
) -> None:
    body = {"code": "insufficient_credit", "available_cost": 300}
    upstream.billing = [(402, body, {}), *upstream.billing]

    meta = _events((await client.post(CONVERSATIONS, json=HELLO, headers=_key())).text)[0][1]

    assert_matches("StreamMeta", meta)
    assert meta["shortened_by_credit"] is True
    costs = [body.get("estimated_cost") for path, body in upstream.reservations]
    assert sorted(cost for cost in costs if cost is not None) == [300, 900]


def _with_image(file_id: uuid.UUID) -> dict[str, Any]:
    return {"content": [*HELLO["content"], {"type": "image", "file_id": str(file_id)}]}


async def test_eklenen_gorsel_modele_gider_ve_mesajda_gorunur(
    client: AsyncClient, upstream: Upstream
) -> None:
    file_id = uuid.uuid4()
    upstream.files = [{"file_id": str(file_id), "width": 640, "height": 480}]

    started = await client.post(CONVERSATIONS, json=_with_image(file_id), headers=_key())

    assert started.status_code == 200
    size = {"type": "image", "width": 640, "height": 480}
    text = {"type": "text", "text": "Merhaba"}
    estimated, completed = upstream.messages
    assert estimated[0]["content"] == [size | {"content_type": None, "data": None}, text]
    assert completed[0]["content"] == [size | {"content_type": "image/png", "data": "UE5H"}, text]
    (conversation,) = (await client.get(CONVERSATIONS)).json()["items"]
    listed = await client.get(f"{CONVERSATIONS}/{conversation['id']}/messages")
    question = next(item for item in listed.json()["items"] if item["role"] == "user")
    assert_matches("Message", question)
    assert (question["kind"], question["files"]) == ("text", [{"file_id": str(file_id)}])


async def test_eklenemeyen_gorsel_422_alir(client: AsyncClient) -> None:
    response = await client.post(CONVERSATIONS, json=_with_image(uuid.uuid4()), headers=_key())

    assert (response.status_code, response.json()["code"]) == (422, "image_not_available")


async def test_gorsel_okuyamayan_model_422_alir(client: AsyncClient, upstream: Upstream) -> None:
    file_id = uuid.uuid4()
    upstream.files = [{"file_id": str(file_id), "width": 640, "height": 480}]
    upstream.estimate = Response(422, json={"code": "model_cannot_see_images"})

    response = await client.post(CONVERSATIONS, json=_with_image(file_id), headers=_key())

    assert (response.status_code, response.json()["code"]) == (422, "model_cannot_see_images")


@pytest.mark.parametrize(
    ("topic", "code"),
    [("hate", "content_blocked"), ("self_harm", "content_blocked_self_harm")],
)
async def test_denetime_takilan_istek_reddedilir(
    client: AsyncClient, upstream: Upstream, topic: str, code: str
) -> None:
    body = {"is_allowed": False, "topic": topic, "checked_topics": ["hate", "self_harm"]}
    upstream.moderation = Response(200, json=body)

    response = await client.post(CONVERSATIONS, json=HELLO, headers=_key())

    assert (response.status_code, response.json()["code"]) == (422, code)
    # Kullanıcıya hangi konuya takıldığı söylenmiyor.
    assert topic not in response.text or code.endswith(topic)


async def test_denetim_cevap_vermezse_istek_gecer(client: AsyncClient, upstream: Upstream) -> None:
    upstream.moderation = Response(503)

    response = await client.post(CONVERSATIONS, json=HELLO, headers=_key())

    assert response.status_code == 200
