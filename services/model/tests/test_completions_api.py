"""POST /internal/completions: gerçek uygulama, PostgreSQL, Redis ve başlangıç verisi ile.

Yalnızca LiteLLM ve token'ın imza kontrolü taklit edilir. Olaylar contracts/openapi/model.yaml'a
göre denetlenir.
"""

import asyncio
import json
import threading
import uuid
from collections.abc import AsyncIterator, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from pydantic import SecretStr
from sqlalchemy import create_engine, delete, update

from model_service.adapters.tables import (
    metadata,
    model_prices,
    models,
    system_prompt_publications,
    system_prompts,
)
from model_service.config import ModelApiSettings
from model_service.domain.system_prompt import SYSTEM_PROMPT
from model_service.main import create_app
from model_service.seed import FAKE_MODELS, seed

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "openapi" / "model.yaml"
URL = "/internal/completions"
IDS = {model.name: str(model.id) for model in FAKE_MODELS}


SEARCH_STREAM = (Path(__file__).parent / "data" / "web_search_stream.sse").read_bytes()


class FakeVerifier:
    """İmzayı geçerli sayar ve token'ın chat servisine ait olduğunu söyler."""

    async def verify(self, token: str) -> dict[str, Any]:
        return {"azp": "chat"}


class FakeAdminVerifier:
    async def verify(self, token: str) -> dict[str, Any]:
        ids = {"uid": str(uuid.uuid4()), "wids": [str(uuid.uuid4())]}
        return {"sub": "kc", "roles": ["admin"], "acr": "mfa", **ids}


class SilentAfterStart(httpx2.AsyncByteStream):
    """Bir parça metin gönderir, sonra bağlantı kapatılana kadar susar."""

    def __init__(self) -> None:
        self.silent = threading.Event()
        self.closed = threading.Event()

    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b'data: {"choices": [{"delta": {"content": "Merhaba!"}}]}\n\n'
        self.silent.set()
        await asyncio.sleep(30)

    async def aclose(self) -> None:
        self.closed.set()


class FakeLiteLLM:
    """fake-chat cevap verir, fake-cut yarıda kalır, fake-error 503 döner, fake-slow susar."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.slow = SilentAfterStart()
        self.down = False

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.method == "GET":
            return httpx2.Response(200, json={"data": [{"id": name} for name in IDS]})
        body = json.loads(request.content)
        self.calls.append(body)
        if body["model"] == "fake-error" or self.down:
            return httpx2.Response(503)
        if request.url.path == "/v1/responses":
            return httpx2.Response(200, content=SEARCH_STREAM)
        if body["model"] == "fake-slow":
            return httpx2.Response(200, stream=self.slow)
        chunks: list[dict[str, Any]] = [
            {"choices": [{"delta": {"content": "Mer"}}]},
            {"choices": [{"delta": {"content": "haba\n"}}]},
        ]
        if body["model"] == "fake-chat":
            chunks += [
                {"choices": [{"delta": {}, "finish_reason": "stop"}]},
                {
                    "choices": [],
                    "usage": {
                        "prompt_tokens": 9,
                        "completion_tokens": 22,
                        "completion_tokens_details": {"reasoning_tokens": 15},
                        "prompt_tokens_details": {"cached_tokens": 0},
                    },
                },
            ]
        lines = [f"data: {json.dumps(chunk)}\n\n" for chunk in chunks]
        return httpx2.Response(200, content="".join([*lines, "data: [DONE]\n\n"]).encode())


@pytest.fixture
def litellm() -> FakeLiteLLM:
    return FakeLiteLLM()


@pytest.fixture
def live_settings(
    settings: ModelApiSettings, empty_database_url: str, redis_url: str
) -> ModelApiSettings:
    engine = create_engine(empty_database_url)
    with engine.begin() as connection:
        metadata.create_all(connection)
        seed(connection)
    engine.dispose()
    return settings.model_copy(
        update={"database_url": SecretStr(empty_database_url), "redis_url": SecretStr(redis_url)}
    )


def _client(settings: ModelApiSettings, litellm: FakeLiteLLM) -> TestClient:
    app: FastAPI = create_app(settings, litellm_transport=httpx2.MockTransport(litellm))
    app.state.token_verifier = FakeVerifier()
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    options = {"loop_factory": asyncio.SelectorEventLoop}
    return TestClient(app, backend_options=options, headers={"Authorization": "Bearer t-1"})


@pytest.fixture
def client(live_settings: ModelApiSettings, litellm: FakeLiteLLM) -> Iterator[TestClient]:
    with _client(live_settings, litellm) as client:
        yield client


def _body(primary: str = "fake-chat", fallback: str | None = None, **changes: Any) -> Any:
    selection = {
        "selection_mode": "auto",
        "requested_model_id": None,
        "primary_model_id": IDS[primary],
        "fallback_model_id": None if fallback is None else IDS[fallback],
        "task_type": "general",
        "classifier_version": "rules-v0",
    }
    message = {"role": "user", "content": [{"type": "text", "text": "se"}, *_text("lam")]}
    return {
        "message_id": str(uuid.uuid4()),
        "messages": [message],
        "selection": selection,
        "max_output_tokens": 100,
        "deadline_at": (datetime.now(UTC) + timedelta(minutes=5)).isoformat(),
    } | changes


def _text(text: str) -> list[dict[str, str]]:
    return [{"type": "text", "text": text}]


def _events(body: str) -> list[tuple[str, dict[str, Any]]]:
    """SSE metnini (olay, veri) çiftlerine ayırır."""
    events = []
    for block in body.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((fields["event"], json.loads(fields["data"])))
    return events


def _check(data: dict[str, Any], schema: str) -> None:
    contract = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    root = {"$ref": f"#/components/schemas/{schema}", "components": contract["components"]}
    checker = Draft202012Validator.FORMAT_CHECKER
    Draft202012Validator(root, format_checker=checker).validate(data)


def _check_interrupted(data: dict[str, Any]) -> None:
    """Yarıda kalan 8 baytlık cevabın sayıları. Giriş, sistem promptu ve "selam"dır."""
    input_tokens = (len(SYSTEM_PROMPT.text.encode()) + 5) // 4
    assert (data["input_tokens"], data["output_tokens"]) == (input_tokens, 2)
    assert data["cost"] == input_tokens * 300 + 2 * 1_500


def test_cevap_akar_ve_done_ile_biter(client: TestClient, litellm: FakeLiteLLM) -> None:
    response = client.post(URL, json=_body())

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    *deltas, (last, done) = _events(response.text)
    assert deltas == [("delta", {"text": "Mer"}), ("delta", {"text": "haba\n"})]
    assert last == "done"
    _check(deltas[0][1], "CompletionDelta")
    _check(done, "CompletionDone")
    assert done.pop("latency_ms") >= 0
    assert done == {
        "model_id": IDS["fake-chat"],
        "fallback_from_model_id": None,
        "finish_reason": "stop",
        "input_tokens": 9,
        "output_tokens": 22,
        "reasoning_tokens": 15,
        "cached_input_tokens": 0,
        "cache_write_tokens": 0,
        "input_per_mtok": 300_000_000,
        "output_per_mtok": 1_500_000_000,
        "cache_read_per_mtok": None,
        "cache_write_per_mtok": None,
        # 9 x 300 + 22 x 1.500 = 2.700 + 33.000.
        "cost": 35_700,
        "platform_cost": 0,
        "cost_notes": [],
        "usage_estimated": False,
        "selection_mode": "auto",
        "requested_model_id": None,
        "task_type": "general",
        "classifier_version": "rules-v0",
        "system_prompt_version": SYSTEM_PROMPT.version,
        "reasoning_effort": None,
        "web_search_calls": 0,
        "web_search_cost": 0,
        "web_search_per_call": None,
        "key_costs": [],
        "fallback_from_cost": 0,
        "sources": [],
    }
    (call,) = litellm.calls
    assert call["messages"] == [
        {"role": "system", "content": SYSTEM_PROMPT.text},
        {"role": "user", "content": "selam"},
    ]
    assert call["max_tokens"] == 100


def test_yedegin_cevabi_ilk_modeli_de_soyler(client: TestClient) -> None:
    response = client.post(URL, json=_body("fake-error", "fake-chat"))

    last, done = _events(response.text)[-1]
    assert last == "done"
    assert done["model_id"] == IDS["fake-chat"]
    assert done["fallback_from_model_id"] == IDS["fake-error"]
    # Ek tutarın tamamı ilk modelin iki başarısız denemesinindir.
    assert done["fallback_from_cost"] == done["platform_cost"] > 0


def test_yarida_kalan_cevap_error_ile_biter(client: TestClient) -> None:
    response = client.post(URL, json=_body("fake-cut", "fake-chat"))

    *deltas, (last, error) = _events(response.text)
    assert [name for name, _ in deltas] == ["delta", "delta"]
    assert last == "error"
    _check(error, "CompletionError")
    assert error["code"] == "provider_error"
    assert error["system_prompt_version"] == SYSTEM_PROMPT.version
    _check_interrupted(error)


def test_hic_baslamayan_cevapta_sayilar_bostur(client: TestClient) -> None:
    ((last, error),) = _events(client.post(URL, json=_body("fake-error")).text)

    assert last == "error"
    _check(error, "CompletionError")
    assert (error["input_tokens"], error["input_per_mtok"], error["cost"]) == (None, None, 0)
    # İki istek de 500 aldı. Giriş tahmini platformun gideridir.
    input_tokens = (len(SYSTEM_PROMPT.text.encode()) + 5) // 4
    assert error["platform_cost"] == 2 * input_tokens * 300
    assert error["cost_notes"] == ["no_usage_reported", "failed_attempt"]


def test_ayni_mesaj_ikinci_kez_409_alir(client: TestClient, litellm: FakeLiteLLM) -> None:
    body = _body()
    client.post(URL, json=body)

    response = client.post(URL, json=body)

    assert (response.status_code, response.json()["code"]) == (409, "completion_exists")
    assert len(litellm.calls) == 1


def test_katalogda_olmayan_model_422_alir(client: TestClient) -> None:
    body = _body()
    body["selection"]["primary_model_id"] = str(uuid.uuid4())

    response = client.post(URL, json=body)

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")


def test_tek_basina_sigmayan_soru_422_alir(client: TestClient, litellm: FakeLiteLLM) -> None:
    body = _body()
    body["messages"][0]["content"] = _text("a" * 256_000)

    response = client.post(URL, json=body)

    assert (response.status_code, response.json()["code"]) == (422, "context_too_long")
    assert litellm.calls == []


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"messages": []}, "messages"),
        ({"max_output_tokens": 0}, "max_output_tokens"),
        # Saat dilimi olmayan zaman hangi an olduğunu söylemez.
        ({"deadline_at": "2026-12-14T09:00:00"}, "deadline_at"),
    ],
)
def test_gecersiz_istek_mesaji_harcamaz(
    client: TestClient, changes: dict[str, Any], field: str
) -> None:
    body = _body()

    response = client.post(URL, json=body | changes)

    assert response.status_code == 422
    assert [error["field"] for error in response.json()["errors"]] == [field]
    assert client.post(URL, json=body).status_code == 200


def test_redise_ulasilamazsa_503_doner_ve_model_cagrilmaz(
    live_settings: ModelApiSettings, litellm: FakeLiteLLM, caplog: pytest.LogCaptureFixture
) -> None:
    closed = live_settings.model_copy(update={"redis_url": SecretStr("redis://127.0.0.1:1")})
    with _client(closed, litellm) as client:
        response = client.post(URL, json=_body())

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")
    assert "claims.unavailable" in [record.message for record in caplog.records]
    assert litellm.calls == []


def test_yayinda_sistem_promptu_yoksa_503_doner_ve_model_cagrilmaz(
    live_settings: ModelApiSettings, litellm: FakeLiteLLM, caplog: pytest.LogCaptureFixture
) -> None:
    engine = create_engine(live_settings.database_url.get_secret_value())
    with engine.begin() as connection:
        connection.execute(delete(system_prompt_publications))
    engine.dispose()
    with _client(live_settings, litellm) as client:
        response = client.post(URL, json=_body())

    assert (response.status_code, response.json()["code"]) == (503, "system_prompt_missing")
    assert "system_prompt.missing" in [record.message for record in caplog.records]
    assert litellm.calls == []


def test_token_olmadan_girilmez(settings: ModelApiSettings) -> None:
    response = TestClient(create_app(settings)).post(URL, json=_body())

    assert (response.status_code, response.json()["code"]) == (401, "unauthenticated")


def test_akan_cevap_durdurulur(client: TestClient, litellm: FakeLiteLLM) -> None:
    body = _body("fake-slow", "fake-chat")
    with ThreadPoolExecutor() as pool:
        completion = pool.submit(client.post, URL, json=body)
        assert litellm.slow.silent.wait(10)

        response = client.post(f"{URL}/{body['message_id']}/cancel")

        (_, delta), (last, done) = _events(completion.result(10).text)
    assert (response.status_code, response.content) == (202, b"")
    assert delta == {"text": "Merhaba!"}
    assert (last, done["finish_reason"]) == ("done", "cancelled")
    _check(done, "CompletionDone")
    _check_interrupted(done)
    assert done["usage_estimated"] is True
    assert litellm.slow.closed.is_set()
    assert len(litellm.calls) == 1


def test_baslamadan_durdurulan_cevap_sifir_tokenla_biter(
    client: TestClient, litellm: FakeLiteLLM
) -> None:
    body = _body()
    assert client.post(f"{URL}/{body['message_id']}/cancel").status_code == 202

    ((last, done),) = _events(client.post(URL, json=body).text)

    assert (last, done["finish_reason"]) == ("done", "cancelled")
    _check(done, "CompletionDone")
    assert (done["input_tokens"], done["output_tokens"], done["cost"]) == (0, 0, 0)
    assert litellm.calls == []


def test_durdurma_isareti_konamazsa_503_doner(
    live_settings: ModelApiSettings, litellm: FakeLiteLLM
) -> None:
    closed = live_settings.model_copy(update={"redis_url": SecretStr("redis://127.0.0.1:1")})
    with _client(closed, litellm) as client:
        response = client.post(f"{URL}/{uuid.uuid4()}/cancel")

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")


def test_durdurma_ucuna_token_olmadan_girilmez(settings: ModelApiSettings) -> None:
    response = TestClient(create_app(settings)).post(f"{URL}/{uuid.uuid4()}/cancel")

    assert (response.status_code, response.json()["code"]) == (401, "unauthenticated")


def test_basarisiz_admin_denemeleri_modeli_kullanicilara_kapatmaz(
    client: TestClient, litellm: FakeLiteLLM
) -> None:
    app = client.app
    assert isinstance(app, FastAPI)
    app.state.token_verifier = FakeAdminVerifier()
    litellm.down = True
    # Beş hata devreyi açar (http_client.FAILURE_THRESHOLD).
    for _ in range(5):
        tried = client.post(f"/v1/admin/models/{IDS['fake-chat']}/try").json()
        assert tried["error"] == "provider_error"

    litellm.down = False
    app.state.token_verifier = FakeVerifier()

    assert _events(client.post(URL, json=_body()).text)[-1][0] == "done"


def test_biten_cevabin_harcamasi_sonradan_okunur(client: TestClient) -> None:
    body = _body()
    _, done = _events(client.post(URL, json=body).text)[-1]

    response = client.get(f"{URL}/{body['message_id']}/spending")

    assert response.status_code == 200
    spending = response.json()
    _check(spending, "CompletionSpending")
    assert spending.pop("state") == "finished"
    assert spending == {name: done[name] for name in spending}
    assert "haba" not in response.text


def test_bilinmeyen_mesajin_harcamasi_404_doner(client: TestClient) -> None:
    response = client.get(f"{URL}/{uuid.uuid4()}/spending")

    assert (response.status_code, response.json()["code"]) == (404, "not_found")


def test_harcama_okunamazsa_503_doner(
    live_settings: ModelApiSettings, litellm: FakeLiteLLM
) -> None:
    closed = live_settings.model_copy(update={"redis_url": SecretStr("redis://127.0.0.1:1")})
    with _client(closed, litellm) as client:
        response = client.get(f"{URL}/{uuid.uuid4()}/spending")

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")


def test_harcamayi_yalnizca_chat_okur(settings: ModelApiSettings) -> None:
    app = create_app(settings)
    path = f"{URL}/{uuid.uuid4()}/spending"
    assert TestClient(app).get(path).status_code == 401

    app.state.token_verifier = FakeAdminVerifier()
    response = TestClient(app).get(path, headers={"Authorization": "Bearer t-1"})

    assert (response.status_code, response.json()["code"]) == (403, "forbidden")


def test_aramali_cevap_durumunu_kaynaklarini_ve_ucretini_bildirir(
    client: TestClient, litellm: FakeLiteLLM, empty_database_url: str
) -> None:
    engine = create_engine(empty_database_url)
    with engine.begin() as connection:
        connection.execute(update(models).values(capabilities=["web_search"]))
        connection.execute(update(model_prices).values(web_search_per_call=1_000_000))
        connection.execute(update(system_prompts).values(search_text="Bugün {tarih}."))
    engine.dispose()
    body = _body()
    body["selection"]["web_search"] = True

    events = _events(client.post(URL, json=body).text)

    searches = [data for name, data in events if name == "search"]
    assert [data["status"] for data in searches] == [
        *("started", "done"),
        *("started", "done"),
        *("started", "failed"),
    ]
    _check(searches[0], "CompletionSearch")
    name, done = events[-1]
    assert name == "done"
    _check(done, "CompletionDone")
    assert (done["web_search_calls"], done["web_search_cost"]) == (2, 2_000_000)
    assert done["system_prompt_version"] == "v1+search"
    assert done["sources"][0]["url"] == "https://www.investing.com/currencies/usd-try"
    assert len(done["sources"]) == 5
    spending = client.get(f"{URL}/{body['message_id']}/spending").json()
    _check(spending, "CompletionSpending")
    assert spending["web_search_cost"] == 2_000_000
