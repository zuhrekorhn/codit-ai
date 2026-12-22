"""POST /internal/completions/route: gerçek uygulama ve PostgreSQL ile, LiteLLM taklit."""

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
from sqlalchemy import Engine, delete, insert, select, update

from model_service.adapters.tables import metadata, outbox, routing_rules, system_prompts
from model_service.config import ModelApiSettings
from model_service.domain.task_type import TASK_SECTION
from model_service.main import create_app
from model_service.seed import FAKE_MODEL_ID, SYSTEM_USER_ID, seed

URL = "/internal/completions/route"
EVENT = Path(__file__).parents[3] / "contracts/events/model.tried.v1.json"
INSTRUCTIONS = "Resim isterse çiz."
USAGE = {
    "prompt_tokens": 200,
    "completion_tokens": 40,
    "completion_tokens_details": {"reasoning_tokens": 10},
    "prompt_tokens_details": {"cached_tokens": 0},
}


class Silent(httpx2.AsyncByteStream):
    async def __aiter__(self) -> AsyncIterator[bytes]:
        await asyncio.sleep(30)
        yield b""


class FakeLiteLLM:
    """answer metnini akıtır. Sayıysa o durum kodunu döner, None ise hiç cevap vermez."""

    def __init__(self) -> None:
        self.answer: str | int | None = '{"draw": false, "prompt": ""}'
        self.sent: list[dict[str, Any]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.sent.append(json.loads(request.content))
        if self.answer is None:
            return httpx2.Response(200, stream=Silent())
        if isinstance(self.answer, int):
            return httpx2.Response(self.answer)
        chunks: list[dict[str, Any]] = [
            {"choices": [{"delta": {"content": self.answer}}]},
            {"choices": [{"delta": {}, "finish_reason": "stop"}]},
            {"choices": [], "usage": USAGE},
        ]
        lines = [f"data: {json.dumps(chunk)}\n\n" for chunk in chunks]
        return httpx2.Response(200, content="".join([*lines, "data: [DONE]\n\n"]).encode())


class FakeVerifier:
    def __init__(self, service: str) -> None:
        self._service = service

    async def verify(self, token: str) -> dict[str, Any]:
        return {"azp": self._service}


@pytest.fixture
def litellm() -> FakeLiteLLM:
    return FakeLiteLLM()


@pytest.fixture
def ready_engine(engine: Engine) -> Engine:
    """Router kuralı ve promptun görsel bölümü yazılmış veritabanı."""
    with engine.begin() as connection:
        metadata.create_all(connection)
        seed(connection)
        connection.execute(
            insert(routing_rules).values(
                id=uuid.uuid4(),
                task_type="router",
                primary_model_id=FAKE_MODEL_ID,
                updated_by=SYSTEM_USER_ID,
            )
        )
        connection.execute(update(system_prompts).values(image_text=INSTRUCTIONS))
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


def _ask(client: TestClient, *texts: str) -> str | None:
    drawing: str | None = _route(client, *texts)["drawing"]
    return drawing


def _route(client: TestClient, *texts: str) -> dict[str, Any]:
    """Mesajlar sırayla kullanıcının ve modelindir."""
    messages = [
        {
            "role": "user" if position % 2 == 0 else "assistant",
            "content": [{"type": "text", "text": text}],
        }
        for position, text in enumerate(texts)
    ]
    response = client.post(URL, json={"messages": messages})
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    assert body.keys() == {"drawing", "task_type", "classifier_version"}
    return body


def _events(engine: Engine) -> list[dict[str, Any]]:
    schema = json.loads(EVENT.read_text(encoding="utf-8"))["properties"]["payload"]
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    with engine.connect() as connection:
        payloads = [row.payload for row in connection.execute(select(outbox))]
    for payload in payloads:
        validator.validate(payload)
        assert payload["purpose"] == "route"
    return payloads


def test_gorsel_isteyen_mesajin_tarifi_doner(client: TestClient, litellm: FakeLiteLLM) -> None:
    litellm.answer = '{"draw": true, "prompt": " Sahilde oturan kısa saçlı bir kız. "}'

    drawing = _ask(client, "bir kız çiz", "[görsel]", "saçları kısa olsun")

    assert drawing == "Sahilde oturan kısa saçlı bir kız."
    (sent,) = litellm.sent
    assert [message["content"] for message in sent["messages"]] == [
        f"{INSTRUCTIONS}\n\n{TASK_SECTION}",
        "bir kız çiz",
        "[görsel]",
        "saçları kısa olsun",
    ]
    assert sent["response_format"]["json_schema"]["strict"] is True


def test_gorsel_istemeyen_mesajda_null_doner_tutari_yazilir(
    client: TestClient, ready_engine: Engine
) -> None:
    assert _ask(client, "bu tabloyu çiz") is None

    (event,) = _events(ready_engine)
    # 200 x 300 + 40 x 1.500 = 60.000 + 60.000
    assert (event["cost"], event["error_code"]) == (120_000, None)
    assert event["model_id"] == str(FAKE_MODEL_ID)


@pytest.mark.parametrize(
    ("answer", "code", "notes"),
    [
        (500, "provider_error", ["cost_unknown"]),
        (429, "rate_limited", []),
        (None, "timeout", ["cost_unknown"]),
    ],
)
def test_cevap_gelmezse_mesaj_normal_cevaplanir(
    client: TestClient,
    litellm: FakeLiteLLM,
    ready_engine: Engine,
    answer: int | None,
    code: str,
    notes: list[str],
) -> None:
    litellm.answer = answer

    assert _ask(client, "bir kız çiz") is None

    (event,) = _events(ready_engine)
    assert (event["error_code"], event["cost"], event["cost_notes"]) == (code, 0, notes)


@pytest.mark.parametrize(
    "answer",
    [
        "Merhaba",
        "[]",
        '{"draw": true}',
        '{"draw": true, "prompt": " "}',
        '{"draw": 1, "prompt": "a"}',
    ],
)
def test_okunamayan_cevap_gorsel_istegi_sayilmaz(
    client: TestClient, litellm: FakeLiteLLM, ready_engine: Engine, answer: str
) -> None:
    litellm.answer = answer

    assert _ask(client, "bir kız çiz") is None
    # Cevap geldi, ücreti yazılır.
    assert [event["cost"] for event in _events(ready_engine)] == [120_000]


@pytest.mark.parametrize("missing", ["router", "image", "image_text"])
def test_kurallardan_ya_da_bolumden_biri_yoksa_model_cagrilmaz(
    client: TestClient, litellm: FakeLiteLLM, ready_engine: Engine, missing: str
) -> None:
    with ready_engine.begin() as connection:
        if missing == "image_text":
            connection.execute(update(system_prompts).values(image_text=None))
        else:
            connection.execute(delete(routing_rules).where(routing_rules.c.task_type == missing))

    assert _ask(client, "bir kız çiz") is None
    assert (litellm.sent, _events(ready_engine)) == ([], [])
    route = _route(client, "bir kız çiz")
    assert (route["task_type"], route["classifier_version"]) == (None, "none")


def test_uzun_sohbetin_son_sekiz_mesaji_ve_uzun_mesajin_iki_ucu_gider(
    client: TestClient, litellm: FakeLiteLLM
) -> None:
    _ask(client, *(str(number) for number in range(10)), "b" * 1_500 + "s" * 1_500)

    texts = [message["content"] for message in litellm.sent[0]["messages"][1:]]
    # Sekizinci mesaj modelindi, geçmiş kullanıcıyla başlasın diye o da çıkar.
    assert texts[:-1] == ["4", "5", "6", "7", "8", "9"]
    assert texts[-1] == "b" * 1_000 + "\n…\n" + "s" * 1_000


def test_yalnizca_chat_sorabilir(app: FastAPI, client: TestClient) -> None:
    app.state.token_verifier = FakeVerifier("billing")

    assert client.post(URL, json={"messages": []}).status_code == 403


VERSION = "llm-v1/fake-chat/default"


def test_mesajin_turu_ve_kimin_tahmini_oldugu_doner(
    client: TestClient, litellm: FakeLiteLLM
) -> None:
    litellm.answer = '{"draw": false, "prompt": "", "task_type": "coding"}'

    assert _route(client, "kod yaz") == {
        "drawing": None,
        "task_type": "coding",
        "classifier_version": VERSION,
    }


@pytest.mark.parametrize("task_type", ['"şiir"', "3", "null", "[]"])
def test_taninmayan_tur_yazilmaz_cizim_korunur(
    client: TestClient, litellm: FakeLiteLLM, task_type: str
) -> None:
    litellm.answer = f'{{"draw": true, "prompt": "Kedi", "task_type": {task_type}}}'

    assert _route(client, "kedi çiz") == {
        "drawing": "Kedi",
        "task_type": None,
        "classifier_version": VERSION,
    }


@pytest.mark.parametrize("answer", [500, None, "Merhaba"])
def test_cevap_alinamayan_tahminin_surumu_yine_yazilir(
    client: TestClient, litellm: FakeLiteLLM, answer: str | int | None
) -> None:
    litellm.answer = answer

    route = _route(client, "kod yaz")

    assert (route["task_type"], route["classifier_version"]) == (None, VERSION)
