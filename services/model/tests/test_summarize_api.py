"""POST /internal/completions/summarize: gerçek uygulama ve PostgreSQL ile, LiteLLM taklit."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from pydantic import SecretStr
from sqlalchemy import Engine, insert, select, update

from model_service.adapters.tables import metadata, models, outbox, routing_rules
from model_service.application import summarize_conversation
from model_service.config import ModelApiSettings
from model_service.domain.completion import ChatMessage
from model_service.domain.conversation_summary import is_too_short
from model_service.main import create_app
from model_service.seed import FAKE_MODEL_ID, SYSTEM_USER_ID, seed

URL = "/internal/completions/summarize"
EVENT = Path(__file__).parents[3] / "contracts/events/model.tried.v1.json"
# seed'deki ikinci açık model, fake-detailed.
FAKE_DETAILED_MODEL_ID = uuid.UUID("5e1d0000-0000-4000-8000-00000000000b")
SECRET = "Kızımın fıstık alerjisi var"
USAGE = {
    "prompt_tokens": 10_000,
    "completion_tokens": 2_000,
    "completion_tokens_details": {"reasoning_tokens": 100},
    "prompt_tokens_details": {"cached_tokens": 0},
}


SUMMARY = "## Kararlar\nLogo yeşil olacak, çünkü bordo koyu zeminde okunmuyor."


class Silent(httpx2.AsyncByteStream):
    async def __aiter__(self) -> AsyncIterator[bytes]:
        await asyncio.sleep(30)
        yield b""


class FakeLiteLLM:
    """answer metnini akıtır. Sayıysa o durum kodunu döner, None ise hiç cevap vermez."""

    def __init__(self) -> None:
        self.answer: str | int | None = SUMMARY
        self.finish_reason = "stop"
        self.sent: list[dict[str, Any]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.sent.append(json.loads(request.content))
        if self.answer is None:
            return httpx2.Response(200, stream=Silent())
        if isinstance(self.answer, int):
            return httpx2.Response(self.answer)
        chunks: list[dict[str, Any]] = [
            {"choices": [{"delta": {"content": self.answer}}]},
            {"choices": [{"delta": {}, "finish_reason": self.finish_reason}]},
            {"choices": [], "usage": USAGE},
        ]
        lines = [f"data: {json.dumps(chunk)}\n\n" for chunk in chunks]
        return httpx2.Response(200, content="".join([*lines, "data: [DONE]\n\n"]).encode())


class FakeVerifier:
    def __init__(self, service: str) -> None:
        self.service = service

    async def verify(self, token: str) -> dict[str, Any]:
        return {"azp": self.service}


@pytest.fixture
def litellm() -> FakeLiteLLM:
    return FakeLiteLLM()


@pytest.fixture
def ready_engine(engine: Engine) -> Engine:
    """Özet kuralı fake-chat'i gösterir."""
    with engine.begin() as connection:
        metadata.create_all(connection)
        seed(connection)
        connection.execute(
            insert(routing_rules).values(
                id=uuid.uuid4(),
                task_type="conversation_summary",
                primary_model_id=FAKE_MODEL_ID,
                updated_by=SYSTEM_USER_ID,
            )
        )
    return engine


@pytest.fixture
def app(
    settings: ModelApiSettings, ready_engine: Engine, empty_database_url: str, litellm: FakeLiteLLM
) -> FastAPI:
    app = create_app(
        settings.model_copy(update={"database_url": SecretStr(empty_database_url)}),
        litellm_transport=httpx2.MockTransport(litellm),
    )
    app.state.token_verifier = FakeVerifier("chat")
    return app


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    options = {"loop_factory": asyncio.SelectorEventLoop}
    headers = {"Authorization": "Bearer t-1"}
    with TestClient(app, backend_options=options, headers=headers) as client:
        yield client


def _summarize(
    client: TestClient, model_id: uuid.UUID = FAKE_MODEL_ID, text: str = SECRET
) -> httpx2.Response:
    messages = [
        {"role": "user", "content": [{"type": "text", "text": text}]},
        {"role": "assistant", "content": [{"type": "text", "text": "Not ettim."}]},
    ]
    return client.post(URL, json={"model_id": str(model_id), "messages": messages})


def _event(engine: Engine) -> dict[str, Any]:
    """Tek olayın içeriği, sözleşmeye uyduğu denetlenerek."""
    with engine.connect() as connection:
        (row,) = connection.execute(select(outbox)).all()
    schema = json.loads(EVENT.read_text(encoding="utf-8"))["properties"]["payload"]
    checker = Draft202012Validator.FORMAT_CHECKER
    Draft202012Validator(schema, format_checker=checker).validate(row.payload)
    payload: dict[str, Any] = row.payload
    return payload


def _provider(engine: Engine, model_id: uuid.UUID, provider: str) -> None:
    with engine.begin() as connection:
        connection.execute(update(models).where(models.c.id == model_id).values(provider=provider))


def test_ozet_kuraldaki_modelden_gelir(client: TestClient, litellm: FakeLiteLLM) -> None:
    response = _summarize(client)

    assert (response.status_code, response.json()) == (200, {"summary": SUMMARY})
    (sent,) = litellm.sent
    assert sent["model"] == "fake-chat"
    system, question = sent["messages"]
    assert system["role"] == "system"
    # Mesajlar talimat değil veri olarak gider.
    assert json.loads(question["content"].removeprefix("SOHBET:\n")) == [
        {"kim": "kullanici", "metin": SECRET},
        {"kim": "asistan", "metin": "Not ettim."},
    ]


def test_harcamasi_metinsiz_bir_olayla_bildirilir(client: TestClient, ready_engine: Engine) -> None:
    _summarize(client)

    event = _event(ready_engine)
    assert (event["purpose"], event["error_code"], event["input_tokens"]) == (
        "summary",
        None,
        10_000,
    )
    assert event["cost"] > 0
    assert SECRET not in json.dumps(event, ensure_ascii=False)


def test_baska_firmanin_sohbetini_kendi_modeli_ozetler(
    client: TestClient, ready_engine: Engine, litellm: FakeLiteLLM
) -> None:
    _provider(ready_engine, FAKE_DETAILED_MODEL_ID, "anthropic")

    assert _summarize(client, FAKE_DETAILED_MODEL_ID).status_code == 200

    assert [sent["model"] for sent in litellm.sent] == ["fake-detailed"]


def test_ayni_firmanin_sohbetini_kuraldaki_model_ozetler(
    client: TestClient, litellm: FakeLiteLLM
) -> None:
    _summarize(client, FAKE_DETAILED_MODEL_ID)

    assert [sent["model"] for sent in litellm.sent] == ["fake-chat"]


def test_kural_yoksa_model_cagrilmaz(
    client: TestClient, ready_engine: Engine, litellm: FakeLiteLLM
) -> None:
    with ready_engine.begin() as connection:
        connection.execute(
            routing_rules.delete().where(routing_rules.c.task_type == "conversation_summary")
        )

    response = _summarize(client)

    assert (response.status_code, response.json()) == (200, {"summary": None})
    assert litellm.sent == []


@pytest.mark.parametrize(
    ("answer", "finish_reason"),
    [(SUMMARY, "length"), ("  \n", "stop"), ("Logo yeşil.", "stop"), (500, "stop")],
    ids=["kesilen", "boş", "bölümü atlayan", "sağlayıcı hatası"],
)
def test_kullanilamayan_ozet_donmez_ama_harcamasi_bildirilir(
    client: TestClient,
    ready_engine: Engine,
    litellm: FakeLiteLLM,
    answer: str | int,
    finish_reason: str,
) -> None:
    litellm.answer, litellm.finish_reason = answer, finish_reason

    response = _summarize(client, text=SECRET * 20)

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")
    assert _event(ready_engine)["purpose"] == "summary"


def test_yuzlerce_kisa_sorunun_ozeti_eksik_sayilmaz() -> None:
    messages = [ChatMessage("user", "evet"), ChatMessage("assistant", "Peki.")] * 300

    # Soru başına 1 bayt, ama 2.700 baytlık bölümün yüzde 11'i.
    assert not is_too_short("a" * 300, messages)
    assert is_too_short("a" * 100, messages)


def test_cevap_vermeyen_model_beklenmez(
    client: TestClient,
    ready_engine: Engine,
    litellm: FakeLiteLLM,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(summarize_conversation, "TIME_LIMIT_SECONDS", 0.1)
    litellm.answer = None

    assert _summarize(client).status_code == 503

    event = _event(ready_engine)
    assert (event["error_code"], event["cost_notes"]) == ("timeout", ["cost_unknown"])


def test_bilinmeyen_model_reddedilir(client: TestClient, litellm: FakeLiteLLM) -> None:
    assert _summarize(client, uuid.uuid4()).status_code == 422
    assert litellm.sent == []


def test_yalnizca_chat_cagirabilir(client: TestClient, app: FastAPI) -> None:
    app.state.token_verifier = FakeVerifier("usage")

    assert _summarize(client).status_code == 403
