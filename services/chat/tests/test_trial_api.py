"""Misafirin uçları. Veritabanı gerçek; Keycloak, account ve model sahte."""

import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import jwt
import pytest
from codit_platform.auth import User, current_user
from cryptography.hazmat.primitives.asymmetric import ec
from httpx2 import ASGITransport, AsyncClient, Response
from jwt.algorithms import ECAlgorithm
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.tables import guest_settings
from chat_service.config import ChatApiSettings
from chat_service.main import create_app

pytestmark = pytest.mark.anyio
KEY = ec.generate_private_key(ec.SECP256R1())
MODEL, GUEST, OTHER = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
WORKSPACE, USER = uuid.uuid4(), uuid.uuid4()
CLAIM = f"/v1/workspaces/{WORKSPACE}/conversations/claim"
HELLO = {"content": [{"type": "text", "text": "Merhaba"}]}
CONVERSATIONS = "/v1/trial/conversations"
SELECTION = {
    "selection_mode": "trial",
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
FAILED = RESULT | {"code": "provider_error", "input_tokens": None, "output_tokens": None}


class Upstream:
    """Keycloak, account ve model'in yerine geçer."""

    def __init__(self) -> None:
        self.consume: tuple[int, dict[str, Any]] = (200, {"messages_remaining": 0})
        self.result: tuple[str, dict[str, Any]] = ("done", DONE)
        self.estimates: list[dict[str, Any]] = []
        # model'in görsel isteği kontrolüne verdiği cevap.
        self.drawing: str | None = None
        # Deneme oturumunun account'taki sahibi. None ise oturum bağlanmamıştır.
        self.owner: uuid.UUID | None = None
        self.session_status = 200
        # billing'in rezerv cevabı ve ona gelen istekler.
        self.billing: tuple[int, dict[str, Any], dict[str, str]] = (
            200,
            {"reservation_id": None, "expires_at": "2026-12-19T12:15:00Z"},
            {},
        )
        self.reservations: list[tuple[str, dict[str, Any]]] = []

    def __call__(self, request: httpx2.Request) -> Response:
        path = request.url.path
        if request.url.path == "/internal/spending-limits/today":
            return Response(200, json={"is_total_full": False, "is_free_full": False})
        if request.url.host == "billing":
            self.reservations.append((request.url.path, json.loads(request.content)))
            if request.url.path.endswith("/cancel"):
                return Response(204)
            status_code, body, headers = self.billing
            return Response(status_code, json=body, headers=headers)
        if path == "/internal/trial-token-keys":
            key = json.loads(ECAlgorithm.to_jwk(KEY.public_key()))
            return Response(
                200, json={"keys": [key | {"kid": "tk1", "use": "sig", "alg": "ES256"}]}
            )
        if path.endswith("/consume"):
            status_code, body = self.consume
            return Response(status_code, json=body)
        if path == f"/internal/trial-sessions/{GUEST}":
            owner = None if self.owner is None else str(self.owner)
            return Response(self.session_status, json={"user_id": owner})
        if path.endswith("/estimate"):
            self.estimates.append(json.loads(request.content))
            return Response(
                200, json={"estimated_cost": 9, "max_output_tokens": 4096, "selection": SELECTION}
            )
        if path == "/internal/completions/route":
            return Response(200, json={"drawing": self.drawing})
        if path == "/internal/completions":
            name, data = self.result
            events = [("delta", {"text": "Selam"}), (name, data)]
            return Response(
                200, text="".join(f"event: {n}\ndata: {json.dumps(d)}\n\n" for n, d in events)
            )
        return Response(200, json={"access_token": "servis-token", "expires_in": 300})


@pytest.fixture
def upstream() -> Upstream:
    return Upstream()


@pytest.fixture
async def client(
    settings: ChatApiSettings, upstream: Upstream, engine: AsyncEngine
) -> AsyncIterator[AsyncClient]:
    app = create_app(settings, transport=httpx2.MockTransport(upstream))
    app.dependency_overrides[current_user] = lambda: User(USER, frozenset({WORKSPACE}), frozenset())
    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app), base_url="http://chat", headers=_token(GUEST)
        ) as client,
    ):
        yield client


def _token(session_id: uuid.UUID) -> dict[str, str]:
    claims = {
        "iss": "codit-account",
        "aud": "codit-trial",
        "sub": str(session_id),
        "exp": datetime.now(UTC) + timedelta(days=7),
    }
    return {"X-Trial-Token": jwt.encode(claims, KEY, "ES256", headers={"kid": "tk1"})}


def _key() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


def _meta(response: Response) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    meta: dict[str, Any] = json.loads(response.text.split("data: ", 1)[1].split("\n", 1)[0])
    return meta


def _code(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


async def test_misafir_yazar_ve_sohbetini_geri_okur(
    client: AsyncClient, upstream: Upstream
) -> None:
    response = await client.post(CONVERSATIONS, json=HELLO, headers=_key())

    meta = _meta(response)
    assert "event: done" in response.text
    assert upstream.estimates[0]["selection_mode"] == "trial"
    (conversation,) = (await client.get(CONVERSATIONS)).json()["items"]
    assert conversation["id"] == meta["conversation_id"]
    page = (await client.get(f"{CONVERSATIONS}/{meta['conversation_id']}/messages")).json()
    assert [m["content"][0]["text"] for m in page["items"]] == ["Selam", "Merhaba"]
    answer = (await client.get(f"/v1/trial/messages/{meta['message_id']}")).json()
    assert answer["status"] == "completed"
    stopped = await client.post(f"/v1/trial/messages/{meta['message_id']}/cancel")
    assert stopped.status_code == 200


async def test_tokensiz_ya_da_gecersiz_tokenla_girilemez(client: AsyncClient) -> None:
    for headers in ({"X-Trial-Token": ""}, {"X-Trial-Token": "bozuk"}):
        response = await client.get(CONVERSATIONS, headers=headers)
        assert _code(response) == (401, "unauthenticated")
    del client.headers["X-Trial-Token"]
    assert _code(await client.get(CONVERSATIONS)) == (401, "unauthenticated")


async def test_baska_misafirin_sohbeti_gorunmez(client: AsyncClient) -> None:
    meta = _meta(await client.post(CONVERSATIONS, json=HELLO, headers=_key()))
    messages = f"{CONVERSATIONS}/{meta['conversation_id']}/messages"
    message = f"/v1/trial/messages/{meta['message_id']}"
    other = _token(OTHER)

    assert (await client.get(CONVERSATIONS, headers=other)).json() == {"items": []}
    responses = [
        await client.get(messages, headers=other),
        await client.get(message, headers=other),
        await client.post(f"{message}/cancel", headers=other),
        await client.post(messages, json=HELLO, headers=other | _key()),
        await client.post(f"{message}/regenerate", headers=other | _key()),
    ]
    assert [_code(response) for response in responses] == [(404, "not_found")] * 5


@pytest.mark.parametrize(
    ("consumed", "expected"),
    [
        ((429, {"code": "trial_exhausted"}), (429, "trial_exhausted")),
        ((403, {"code": "trial_closed"}), (403, "trial_closed")),
        ((409, {"code": "trial_session_claimed"}), (401, "trial_session_claimed")),
        ((404, {"code": "not_found"}), (401, "unauthenticated")),
        ((503, {"code": "service_unavailable"}), (503, "service_unavailable")),
    ],
)
async def test_hak_verilmezse_mesaj_kaydedilmez(
    client: AsyncClient,
    upstream: Upstream,
    consumed: tuple[int, dict[str, Any]],
    expected: tuple[int, str],
) -> None:
    upstream.consume = consumed

    response = await client.post(CONVERSATIONS, json=HELLO, headers=_key())

    assert _code(response) == expected
    assert (await client.get(CONVERSATIONS)).json() == {"items": []}


async def test_uzun_mesaj_yoneticinin_koydugu_sinirla_reddedilir(
    client: AsyncClient, upstream: Upstream, engine: AsyncEngine
) -> None:
    async def ask(characters: int) -> Response:
        content = {"content": [{"type": "text", "text": "a" * characters}]}
        return await client.post(CONVERSATIONS, json=content, headers=_key())

    refused = await ask(4_001)
    assert _code(refused) == (422, "validation_failed")
    assert refused.json()["errors"] == [{"field": "content", "code": "too_long", "limit": 4_000}]
    assert upstream.estimates == []

    async with engine.begin() as connection:
        await connection.execute(update(guest_settings).values(max_characters=500))
    assert (await ask(501)).json()["errors"][0]["limit"] == 500
    assert (await ask(500)).status_code == 200


async def test_hata_veren_cevap_yeniden_istenir(client: AsyncClient, upstream: Upstream) -> None:
    upstream.result = ("error", FAILED)
    failed = _meta(await client.post(CONVERSATIONS, json=HELLO, headers=_key()))
    upstream.result = ("done", DONE)
    path = "/v1/trial/messages/{}/regenerate"

    retried = _meta(await client.post(path.format(failed["message_id"]), headers=_key()))

    assert (retried["variant"], retried["user_message_id"]) == (2, None)
    again = await client.post(path.format(retried["message_id"]), headers=_key())
    assert _code(again) == (409, "cannot_regenerate")


async def test_uye_olan_misafirin_sohbeti_hesabina_gecer(
    client: AsyncClient, upstream: Upstream
) -> None:
    meta = _meta(await client.post(CONVERSATIONS, json=HELLO, headers=_key()))
    upstream.owner = USER

    # Cevabı kaybolan istek yeniden gönderilebilir.
    claims = [await client.post(CLAIM) for _ in range(2)]

    expected = {"conversation_ids": [meta["conversation_id"]]}
    assert [(c.status_code, c.json()) for c in claims] == [(200, expected)] * 2
    listed = (await client.get(f"/v1/workspaces/{WORKSPACE}/conversations")).json()["items"]
    assert [item["id"] for item in listed] == [meta["conversation_id"]]
    guest_view = await client.get(f"/v1/trial/messages/{meta['message_id']}")
    assert _code(guest_view) == (404, "not_found")


@pytest.mark.parametrize("owner", [None, OTHER])
async def test_oturum_kullanicinin_degilse_sohbet_alinamaz(
    client: AsyncClient, upstream: Upstream, owner: uuid.UUID | None
) -> None:
    await client.post(CONVERSATIONS, json=HELLO, headers=_key())
    upstream.owner = owner

    assert _code(await client.post(CLAIM)) == (404, "not_found")
    assert len((await client.get(CONVERSATIONS)).json()["items"]) == 1


async def test_baglama_iki_tokeni_de_ister(client: AsyncClient, upstream: Upstream) -> None:
    upstream.owner = USER
    other_workspace = CLAIM.replace(str(WORKSPACE), str(uuid.uuid4()))

    assert _code(await client.post(other_workspace)) == (404, "not_found")
    assert _code(await client.post(CLAIM, headers={"X-Trial-Token": "bozuk"}))[0] == 401
    upstream.session_status = 503
    assert _code(await client.post(CLAIM)) == (503, "service_unavailable")


async def test_gorsel_isteyen_misafire_uyelik_gerektigi_soylenir(
    client: AsyncClient, upstream: Upstream
) -> None:
    upstream.drawing = "Kısa saçlı kız"

    response = await client.post(CONVERSATIONS, json=HELLO, headers=_key())

    assert _code(response) == (403, "membership_required")
    assert (await client.get(CONVERSATIONS)).json() == {"items": []}
    assert (upstream.estimates, upstream.reservations) == ([], [])


async def test_misafirin_mesajina_gorsel_eklenemez(client: AsyncClient, upstream: Upstream) -> None:
    image = {"type": "image", "file_id": str(uuid.uuid4())}
    body = {"content": [*HELLO["content"], image]}

    response = await client.post(CONVERSATIONS, json=body, headers=_key())

    assert response.status_code == 422
    assert response.json()["errors"] == [
        {"field": "content[1].type", "code": "unsupported_content_type"}
    ]
    assert upstream.estimates == []
