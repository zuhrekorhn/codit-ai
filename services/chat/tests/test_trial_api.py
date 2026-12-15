"""Misafirin uçları. Veritabanı gerçek; Keycloak, account ve model sahte."""

import json
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from httpx2 import ASGITransport, AsyncClient, Response
from jwt.algorithms import ECAlgorithm
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.tables import conversations
from chat_service.config import ChatApiSettings
from chat_service.main import create_app

pytestmark = pytest.mark.anyio
KEY = ec.generate_private_key(ec.SECP256R1())
MODEL, GUEST, OTHER = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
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

    def __call__(self, request: httpx2.Request) -> Response:
        path = request.url.path
        if path == "/internal/trial-token-keys":
            key = json.loads(ECAlgorithm.to_jwk(KEY.public_key()))
            return Response(
                200, json={"keys": [key | {"kid": "tk1", "use": "sig", "alg": "ES256"}]}
            )
        if path.endswith("/consume"):
            status_code, body = self.consume
            return Response(status_code, json=body)
        if path.endswith("/estimate"):
            self.estimates.append(json.loads(request.content))
            return Response(
                200, json={"estimated_cost": 9, "max_output_tokens": 4096, "selection": SELECTION}
            )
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


async def test_hata_veren_cevap_yeniden_istenir(client: AsyncClient, upstream: Upstream) -> None:
    upstream.result = ("error", FAILED)
    failed = _meta(await client.post(CONVERSATIONS, json=HELLO, headers=_key()))
    upstream.result = ("done", DONE)
    path = "/v1/trial/messages/{}/regenerate"

    retried = _meta(await client.post(path.format(failed["message_id"]), headers=_key()))

    assert (retried["variant"], retried["user_message_id"]) == (2, None)
    again = await client.post(path.format(retried["message_id"]), headers=_key())
    assert _code(again) == (409, "cannot_regenerate")


async def test_hesaba_baglanan_sohbete_misafir_giremez(
    client: AsyncClient, engine: AsyncEngine
) -> None:
    meta = _meta(await client.post(CONVERSATIONS, json=HELLO, headers=_key()))
    async with engine.begin() as connection:
        owner = {"workspace_id": uuid.uuid4(), "created_by": uuid.uuid4()}
        await connection.execute(update(conversations).values(**owner))

    response = await client.get(f"/v1/trial/messages/{meta['message_id']}")

    assert _code(response) == (404, "not_found")
