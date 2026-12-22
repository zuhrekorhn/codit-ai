"""Sistem promptunun bir sürümünü denemek: gerçek uygulama ve PostgreSQL ile, LiteLLM taklit."""

import json
import uuid
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, func, select, update

from model_service.adapters.tables import model_prices, models, outbox
from model_service.seed import FAKE_IMAGE_MODEL_ID, FAKE_MODEL_ID

pytestmark = pytest.mark.usefixtures("seeded")
URL = "/v1/admin/system-prompts"
CHUNKS: list[dict[str, Any]] = [
    {"choices": [{"delta": {"content": "Mer"}}]},
    {"choices": [{"delta": {"content": "haba"}}]},
    {"choices": [{"delta": {}, "finish_reason": "stop"}]},
    {"choices": [], "usage": {"prompt_tokens": 20, "completion_tokens": 5}},
]


SEARCH_STREAM = (Path(__file__).parent / "data" / "web_search_stream.sse").read_bytes()


class FakeLiteLLM:
    """Listesinde fake-chat ve fake-image var, her soruya Merhaba der."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/v1/models":
            return httpx2.Response(200, json={"data": [{"id": "fake-chat"}, {"id": "fake-image"}]})
        self.sent.append(json.loads(request.content))
        if request.url.path == "/v1/responses":
            return httpx2.Response(200, content=SEARCH_STREAM)
        lines = "".join(f"data: {json.dumps(chunk)}\n\n" for chunk in CHUNKS)
        return httpx2.Response(200, content=(lines + "data: [DONE]\n\n").encode())


@pytest.fixture
def litellm() -> FakeLiteLLM:
    return FakeLiteLLM()


@pytest.fixture
def litellm_transport(litellm: FakeLiteLLM) -> httpx2.AsyncBaseTransport:
    return httpx2.MockTransport(litellm)


def _code(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def _tried_events(url: str) -> int:
    engine = create_engine(url)
    with engine.connect() as connection:
        query = select(func.count()).where(outbox.c.event_type == "model.tried")
        count: int = connection.execute(query).scalar_one()
    engine.dispose()
    return count


def test_kaydedilen_surum_yayina_girmeden_kendi_metniyle_denenir(
    admin_client: TestClient, litellm: FakeLiteLLM, empty_database_url: str
) -> None:
    created = admin_client.post(URL, json={"text": "Hep kısa cevap ver.", "note": "Deneme"})
    version = created.json()["version"]

    response = admin_client.post(
        f"{URL}/{version}/try", json={"model_id": str(FAKE_MODEL_ID), "question": "Selam"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["error"], body["answer"], body["image"]) == (None, "Merhaba", None)
    (sent,) = litellm.sent
    assert sent["messages"] == [
        {"role": "system", "content": "Hep kısa cevap ver."},
        {"role": "user", "content": "Selam"},
    ]
    assert sent["max_tokens"] == 2_500
    # Deneme ücretlidir, usage'a gider. Sürüm yayına girmemiş olarak kalır.
    assert _tried_events(empty_database_url) == 1
    assert admin_client.get(f"{URL}/{version}").json()["is_live"] is False


def _searching_version(client: TestClient) -> str:
    body = {"text": "Kısa yaz.", "search_text": "Bugün {tarih}.", "note": "Arama"}
    version: str = client.post(URL, json=body).json()["version"]
    return version


def _price_search(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(update(model_prices).values(web_search_per_call=1_000_000))
        connection.execute(
            update(models).where(models.c.id == FAKE_MODEL_ID).values(provider="openai")
        )


def test_aramali_deneme_arama_bolumunu_ve_bugunun_tarihini_gonderir(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    _price_search(engine)
    version = _searching_version(admin_client)
    ask = {"model_id": str(FAKE_MODEL_ID), "question": "Dolar kaç TL?", "web_search": True}

    body = admin_client.post(f"{URL}/{version}/try", json=ask).json()

    (sent,) = litellm.sent
    prompt = sent["input"][0]
    assert prompt["role"] == "developer"
    assert prompt["content"].startswith("Kısa yaz.\n\nBugün ")
    assert "{tarih}" not in prompt["content"]
    assert sent["max_tool_calls"] == 2
    assert body["error"] is None
    assert body["usage"]["web_search_calls"] == 2
    # İki aramanın ücreti token'ların tutarına eklenir.
    assert body["cost"] > 2_000_000


def test_arama_bolumu_ya_da_fiyati_yoksa_aramali_deneme_reddedilir(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    ask = {"model_id": str(FAKE_MODEL_ID), "question": "Selam", "web_search": True}
    no_price = admin_client.post(f"{URL}/{_searching_version(admin_client)}/try", json=ask)
    _price_search(engine)
    no_section = admin_client.post(f"{URL}/v1/try", json=ask)

    for response in (no_price, no_section):
        assert _code(response) == (422, "validation_failed")
        assert [error["field"] for error in response.json()["errors"]] == ["web_search"]
    assert litellm.sent == []


def test_gorsel_modeliyle_denenmez(admin_client: TestClient, litellm: FakeLiteLLM) -> None:
    response = admin_client.post(
        f"{URL}/v1/try", json={"model_id": str(FAKE_IMAGE_MODEL_ID), "question": "Selam"}
    )

    assert _code(response) == (422, "kind_mismatch")
    assert litellm.sent == []


@pytest.mark.parametrize(("version", "model_id"), [("v9", FAKE_MODEL_ID), ("v1", uuid.uuid4())])
def test_olmayan_surum_ya_da_model_404_doner(
    admin_client: TestClient, litellm: FakeLiteLLM, version: str, model_id: uuid.UUID
) -> None:
    response = admin_client.post(
        f"{URL}/{version}/try", json={"model_id": str(model_id), "question": "Selam"}
    )

    assert _code(response) == (404, "not_found")
    assert litellm.sent == []


def test_cok_uzun_soru_reddedilir(admin_client: TestClient, litellm: FakeLiteLLM) -> None:
    response = admin_client.post(
        f"{URL}/v1/try", json={"model_id": str(FAKE_MODEL_ID), "question": "a" * 2001}
    )

    assert _code(response) == (422, "validation_failed")
    assert litellm.sent == []
