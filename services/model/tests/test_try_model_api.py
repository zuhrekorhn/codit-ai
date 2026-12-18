"""POST /v1/admin/models/{model_id}/try: gerçek uygulama ve PostgreSQL ile, LiteLLM taklit."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, update

from model_service.adapters.tables import models
from model_service.seed import FAKE_MODEL_ID

pytestmark = pytest.mark.usefixtures("seeded")
URL = "/v1/admin/models"
TRY = f"{URL}/{FAKE_MODEL_ID}/try"
MER = {"choices": [{"delta": {"content": "Mer"}}]}
HABA = {"choices": [{"delta": {"content": "haba"}}]}
STOP: dict[str, Any] = {"choices": [{"delta": {}, "finish_reason": "stop"}]}
USAGE: dict[str, Any] = {
    "choices": [],
    "usage": {
        "prompt_tokens": 20,
        "completion_tokens": 50,
        "completion_tokens_details": {"reasoning_tokens": 40},
        "prompt_tokens_details": {"cached_tokens": 0},
    },
}


class Silent(httpx2.AsyncByteStream):
    async def __aiter__(self) -> AsyncIterator[bytes]:
        await asyncio.sleep(30)
        yield b""


class TimedOut(httpx2.AsyncByteStream):
    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b": ping\n\n"
        raise httpx2.ReadTimeout("gizli metin")


class FakeLiteLLM:
    """Listesinde yalnızca fake-chat var. answer değişmezse Merhaba der."""

    def __init__(self) -> None:
        self.names: list[str] | int | Exception = ["fake-chat"]
        self.answer: httpx2.Response | Exception = _stream(MER, HABA, STOP)
        self.sent: list[dict[str, Any]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        assert request.headers["Authorization"] == "Bearer yok"
        if request.url.path == "/v1/models":
            if isinstance(self.names, Exception):
                raise self.names
            if isinstance(self.names, int):
                return httpx2.Response(self.names)
            return httpx2.Response(200, json={"data": [{"id": name} for name in self.names]})
        self.sent.append(json.loads(request.content))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def _stream(*chunks: dict[str, Any]) -> httpx2.Response:
    lines = [f"data: {json.dumps(chunk)}\n\n" for chunk in chunks]
    return httpx2.Response(200, content="".join([*lines, "data: [DONE]\n\n"]).encode())


@pytest.fixture
def litellm() -> FakeLiteLLM:
    return FakeLiteLLM()


@pytest.fixture
def litellm_transport(litellm: FakeLiteLLM) -> httpx2.AsyncBaseTransport:
    return httpx2.MockTransport(litellm)


def _set(url: str, **values: Any) -> None:
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(update(models).where(models.c.id == FAKE_MODEL_ID).values(**values))
    engine.dispose()


def test_calisan_modelin_cevabi_doner(admin_client: TestClient) -> None:
    response = admin_client.post(TRY)

    assert response.status_code == 200
    body = response.json()
    assert body.pop("latency_ms") >= 0
    assert body == {"error": None, "answer": "Merhaba", "usage": None, "cost": None}


def test_denemenin_tokenlari_ve_tutari_doner(
    admin_client: TestClient, litellm: FakeLiteLLM
) -> None:
    litellm.answer = _stream(MER, HABA, STOP, USAGE)

    body = admin_client.post(TRY).json()

    assert body["usage"] == {
        "input_tokens": 20,
        "output_tokens": 50,
        "reasoning_tokens": 40,
        "counted_by_gateway": False,
    }
    # Örnek modelin fiyatı 1 milyon token için giriş 3 $, çıkış 15 $ (seed.py).
    # 20 x 300 + 50 x 1.500 = 6.000 + 75.000. Düşünme çıkışın içindedir, ayrıca eklenmez.
    assert body["cost"] == 81_000


def test_litellmin_saydigi_deneme_tahmini_oldugunu_soyler(
    admin_client: TestClient, litellm: FakeLiteLLM
) -> None:
    counted = {
        "prompt_tokens": 20,
        "completion_tokens": 50,
        "completion_tokens_details": {"reasoning_tokens": 0, "text_tokens": 50},
    }
    litellm.answer = _stream(MER, HABA, STOP, {"choices": [], "usage": counted})

    body = admin_client.post(TRY).json()

    assert body["usage"]["counted_by_gateway"] is True
    assert body["cost"] == 81_000


def test_istek_kisa_ve_modelin_gecit_adiyla_gider(
    admin_client: TestClient, litellm: FakeLiteLLM
) -> None:
    admin_client.post(TRY)

    (sent,) = litellm.sent
    assert (sent["model"], sent["max_tokens"]) == ("fake-chat", 1_000)
    assert [message["role"] for message in sent["messages"]] == ["system", "user"]


def test_modelin_cevap_siniri_daha_kisaysa_o_gecerlidir(
    admin_client: TestClient, litellm: FakeLiteLLM, empty_database_url: str
) -> None:
    _set(empty_database_url, max_output_tokens=10)

    admin_client.post(TRY)

    assert litellm.sent[0]["max_tokens"] == 10


@pytest.mark.parametrize("saved", ["none", "low", "medium"])
@pytest.mark.parametrize("body", [None, {}])
def test_ayar_gonderilmezse_katalogdaki_denenir(
    admin_client: TestClient,
    litellm: FakeLiteLLM,
    empty_database_url: str,
    saved: str,
    body: dict[str, Any] | None,
) -> None:
    _set(empty_database_url, reasoning_effort=saved)

    admin_client.post(TRY, json=body)

    assert litellm.sent[0]["reasoning_effort"] == saved


def test_kaydedilmemis_ayar_denenir_ve_kaydedilmez(
    admin_client: TestClient, litellm: FakeLiteLLM, empty_database_url: str
) -> None:
    _set(empty_database_url, reasoning_effort="low")

    admin_client.post(TRY, json={"reasoning_effort": "none"})

    assert litellm.sent[0]["reasoning_effort"] == "none"
    assert admin_client.get(f"{URL}/{FAKE_MODEL_ID}").json()["reasoning_effort"] == "low"


def test_null_gonderilirse_model_ayarsiz_denenir(
    admin_client: TestClient, litellm: FakeLiteLLM, empty_database_url: str
) -> None:
    _set(empty_database_url, reasoning_effort="low")

    admin_client.post(TRY, json={"reasoning_effort": None})

    assert "reasoning_effort" not in litellm.sent[0]


@pytest.mark.parametrize("effort", ["high", "", 1])
def test_gecersiz_ayar_modele_gitmeden_reddedilir(
    admin_client: TestClient, litellm: FakeLiteLLM, effort: str | int
) -> None:
    response = admin_client.post(TRY, json={"reasoning_effort": effort})

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
    assert response.json()["errors"] == [{"field": "reasoning_effort", "code": "invalid"}]
    assert litellm.sent == []


def test_litellmde_olmayan_ad_modele_istek_gitmeden_bulunur(
    admin_client: TestClient, litellm: FakeLiteLLM
) -> None:
    litellm.names = ["baska-model"]

    body = admin_client.post(TRY).json()

    assert (body["error"], body["answer"]) == ("unknown_model", None)
    assert (body["usage"], body["cost"]) == (None, 0)
    assert litellm.sent == []


@pytest.mark.parametrize(
    ("answer", "error", "cost"),
    [
        (httpx2.Response(400), "rejected", 0),
        (httpx2.Response(401), "auth_failed", 0),
        (httpx2.Response(403), "auth_failed", 0),
        (httpx2.Response(404), "unknown_model", 0),
        (httpx2.Response(408), "timeout", None),
        # Tanımadığımız bir ret. Ücretsiz olduğunu söyleyemeyiz.
        (httpx2.Response(418), "rejected", None),
        (httpx2.Response(422), "rejected", 0),
        (httpx2.Response(429), "rate_limited", 0),
        (httpx2.Response(500), "provider_error", None),
        (httpx2.Response(503), "provider_error", None),
        (_stream(MER), "provider_error", None),
        (httpx2.ConnectError("gizli metin"), "provider_error", 0),
        (httpx2.Response(200, stream=TimedOut()), "timeout", None),
    ],
)
def test_modelin_hatasi_turuyle_doner(
    admin_client: TestClient, litellm: FakeLiteLLM, answer: Any, error: str, cost: int | None
) -> None:
    litellm.answer = answer

    response = admin_client.post(TRY)

    assert response.status_code == 200
    body = response.json()
    assert (body["error"], body["answer"]) == (error, None)
    assert (body["usage"], body["cost"]) == (None, cost)


def test_susan_model_sure_sinirinda_birakilir(
    admin_client: TestClient, litellm: FakeLiteLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("model_service.application.try_model.TIME_LIMIT_SECONDS", 0.1)
    litellm.answer = httpx2.Response(200, stream=Silent())

    body = admin_client.post(TRY).json()

    assert (body["error"], body["cost"]) == ("timeout", None)
    # Windows'un saati 15 ms'lik adımlarla ilerler, 100 ms biraz eksik ölçülebilir.
    assert 50 <= body["latency_ms"] < 5_000


@pytest.mark.parametrize("names", [401, 500, 503, httpx2.ConnectError("yok")])
def test_litellme_ulasilamazsa_model_suclanmaz(
    admin_client: TestClient, litellm: FakeLiteLLM, names: int | Exception
) -> None:
    litellm.names = names

    response = admin_client.post(TRY)

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")


@pytest.mark.parametrize("status", ["test", "inactive"])
def test_deneme_modelin_durumuna_bakmaz_ve_onu_degistirmez(
    admin_client: TestClient, empty_database_url: str, status: str
) -> None:
    _set(empty_database_url, status=status, deactivated_at=models.c.created_at)
    before = admin_client.get(f"{URL}/{FAKE_MODEL_ID}").json()

    assert admin_client.post(TRY).json()["error"] is None

    assert admin_client.get(f"{URL}/{FAKE_MODEL_ID}").json() == before
    assert admin_client.get("/v1/admin/model/audit-logs").json()["items"] == []


def test_yalnizca_metin_modeli_denenir(
    admin_client: TestClient, litellm: FakeLiteLLM, empty_database_url: str
) -> None:
    _set(empty_database_url, kind="image", context_window=None, max_output_tokens=None)

    response = admin_client.post(TRY)

    assert (response.status_code, response.json()["code"]) == (422, "kind_mismatch")
    assert litellm.sent == []


def test_olmayan_model_404_alir(admin_client: TestClient) -> None:
    response = admin_client.post(f"{URL}/{uuid.uuid4()}/try")

    assert (response.status_code, response.json()["code"]) == (404, "not_found")
