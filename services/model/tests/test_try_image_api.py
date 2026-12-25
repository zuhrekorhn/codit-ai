"""Görsel modelinin denenmesi: gerçek uygulama ve PostgreSQL ile, LiteLLM taklit.

Görsel cevabının biçimi LiteLLM v1.114.2'nin sahte sağlayıcıyla döndüğü cevaptan alındı.
"""

import asyncio
import base64
import json
import re
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
import yaml
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from referencing import Registry
from referencing.jsonschema import DRAFT202012
from sqlalchemy import Engine, delete, select, update

from model_service.adapters.tables import model_image_options, models, outbox
from model_service.adapters.try_events import RESULT_HOLD
from model_service.application import try_model
from model_service.seed import FAKE_IMAGE_MODEL_ID, FAKE_MODEL_ID

pytestmark = pytest.mark.usefixtures("seeded")
ROOT = Path(__file__).parents[3]
EVENT = ROOT / "contracts/events/model.tried.v1.json"
TRY = f"/v1/admin/models/{FAKE_IMAGE_MODEL_ID}/try"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
USAGE = {
    "input_tokens": 34,
    "output_tokens": 272,
    "total_tokens": 306,
    "input_tokens_details": {"text_tokens": 34, "image_tokens": 0},
}


class Silent(httpx2.AsyncByteStream):
    async def __aiter__(self) -> AsyncIterator[bytes]:
        await asyncio.sleep(30)
        yield b""


def _image(usage: dict[str, Any] | None = USAGE) -> httpx2.Response:
    answer: dict[str, Any] = {"created": 1, "data": [{"b64_json": base64.b64encode(PNG).decode()}]}
    if usage is not None:
        answer["usage"] = usage
    return httpx2.Response(200, json=answer)


class FakeLiteLLM:
    """Listesinde fake-chat ve fake-image var. Görsel istenince answer döner."""

    def __init__(self) -> None:
        self.names: list[str] | httpx2.Response = ["fake-chat", "fake-image"]
        self.answer: httpx2.Response = _image()
        self.sent: list[dict[str, Any]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/v1/models":
            if isinstance(self.names, httpx2.Response):
                return self.names
            return httpx2.Response(200, json={"data": [{"id": name} for name in self.names]})
        assert request.url.path == "/v1/images/generations"
        self.sent.append(json.loads(request.content))
        return self.answer


@pytest.fixture
def litellm() -> FakeLiteLLM:
    return FakeLiteLLM()


@pytest.fixture
def litellm_transport(litellm: FakeLiteLLM) -> httpx2.AsyncBaseTransport:
    return httpx2.MockTransport(litellm)


def _validate_result(answer: dict[str, Any]) -> None:
    contracts = ROOT / "contracts/openapi"
    registry: Registry[Any] = Registry().with_resources(
        (
            f"https://contracts/{p.name}",
            DRAFT202012.create_resource(yaml.safe_load(p.read_text(encoding="utf-8"))),
        )
        for p in contracts.glob("*.yaml")
    )
    schema = {"$ref": "https://contracts/model.yaml#/components/schemas/TryResult"}
    checker = Draft202012Validator.FORMAT_CHECKER
    Draft202012Validator(schema, registry=registry, format_checker=checker).validate(answer)


def _events(engine: Engine) -> list[dict[str, Any]]:
    """Denemelerin olayları, sözleşmeye uydukları denetlenerek."""
    with engine.connect() as connection:
        rows = connection.execute(select(outbox)).all()
    schema = json.loads(EVENT.read_text(encoding="utf-8"))["properties"]["payload"]
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    for row in rows:
        validator.validate(row.payload)
    return [row.payload for row in rows]


def _problem(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def test_gorsel_modeli_en_ucuz_satirla_denenir(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    response = admin_client.post(TRY)

    assert response.status_code == 200, response.text
    body = response.json()
    _validate_result(body)
    assert (body["error"], body["answer"]) == (None, None)
    assert body["image"] == {
        "content_type": "image/png",
        "data_base64": base64.b64encode(PNG).decode(),
        "width": 1024,
        "height": 1024,
    }
    assert body["usage"] == {
        "input_tokens": 34,
        "output_tokens": 272,
        "reasoning_tokens": None,
        "counted_by_gateway": False,
        "estimated_from_catalog": False,
        "web_search_calls": 0,
    }
    # 34 x 500.000.000 + 272 x 3.000.000.000 = 833.000.000.000, 1 milyona bölünür.
    assert body["cost"] == 833_000
    assert litellm.sent == [
        {
            "model": "fake-image",
            "prompt": try_model.IMAGE_PROMPT,
            "size": "1024x1024",
            "quality": "low",
            "n": 1,
            "output_format": "png",
        }
    ]
    (event,) = _events(engine)
    uuid.UUID(event.pop("try_id"))
    assert event == {
        "model_id": str(FAKE_IMAGE_MODEL_ID),
        "purpose": "try",
        "error_code": None,
        "finish_reason": "stop",
        "cost": 833_000,
        "cost_notes": [],
        "usage_estimated": False,
        "latency_ms": body["latency_ms"],
        "input_tokens": 34,
        "output_tokens": 272,
        "input_per_mtok": 500_000_000,
        "output_per_mtok": 3_000_000_000,
        "cached_input_tokens": 0,
        "cache_write_tokens": 0,
        "cache_read_per_mtok": None,
        "cache_write_per_mtok": None,
        "reasoning_effort": None,
        "reasoning_tokens": None,
    }


def test_secilen_oran_ve_kalite_denenir(admin_client: TestClient, litellm: FakeLiteLLM) -> None:
    options = {"aspect": "landscape", "quality": "medium"}

    body = admin_client.post(TRY, json={"options": options}).json()

    assert (litellm.sent[0]["size"], litellm.sent[0]["quality"]) == ("1536x1024", "medium")
    assert (body["image"]["width"], body["image"]["height"]) == (1536, 1024)


def test_token_sayisi_gelmezse_katalogdan_hesaplanir(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    # LiteLLM sağlayıcı sayı göndermeyince sıfır yazar.
    litellm.answer = _image({"input_tokens": 0, "output_tokens": 0, "total_tokens": 0})

    body = admin_client.post(TRY).json()

    typical_input = len(try_model.IMAGE_PROMPT.encode()) + 50
    assert body["usage"]["estimated_from_catalog"] is True
    assert (body["usage"]["input_tokens"], body["usage"]["output_tokens"]) == (typical_input, 272)
    assert body["image"] is not None
    (event,) = _events(engine)
    assert (event["usage_estimated"], event["cost_notes"]) == (True, ["no_usage_reported"])
    assert event["cost"] == body["cost"] > 0


def test_reddedilen_gorselin_tutari_bilinmez(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    litellm.answer = httpx2.Response(400, json={"error": {"type": "image_generation_user_error"}})

    body = admin_client.post(TRY).json()

    assert (body["error"], body["cost"], body["image"], body["usage"]) == (
        "rejected",
        None,
        None,
        None,
    )
    (event,) = _events(engine)
    assert (event["error_code"], event["cost"], event["cost_notes"]) == (
        "rejected",
        0,
        ["cost_unknown"],
    )


def test_litellmde_olmayan_gorsel_modeli_istek_gitmeden_bulunur(
    admin_client: TestClient, litellm: FakeLiteLLM
) -> None:
    litellm.names = ["fake-chat"]

    body = admin_client.post(TRY).json()

    assert (body["error"], body["cost"]) == ("unknown_model", 0)
    assert litellm.sent == []


def test_gorsel_zamaninda_gelmezse_tek_istekten_sonra_birakilir(
    admin_client: TestClient, litellm: FakeLiteLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(try_model, "IMAGE_TIME_LIMIT_SECONDS", 1.5)
    monkeypatch.setattr(try_model, "MIN_IMAGE_SECONDS", 0.1)
    litellm.answer = httpx2.Response(200, stream=Silent())

    body = admin_client.post(TRY).json()

    assert (body["error"], body["cost"]) == ("timeout", None)
    assert 1_000 <= body["latency_ms"] < 5_000
    assert len(litellm.sent) == 1


def test_liste_zamaninda_gelmezse_gorsel_istenmez_ve_olay_yazilmaz(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(try_model, "IMAGE_TIME_LIMIT_SECONDS", 0.3)
    litellm.names = httpx2.Response(200, stream=Silent())

    response = admin_client.post(TRY)

    assert _problem(response) == (503, "service_unavailable")
    assert litellm.sent == []
    assert _events(engine) == []


def test_az_sure_kaldiysa_gorsel_istenmez(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(try_model, "MIN_IMAGE_SECONDS", try_model.IMAGE_TIME_LIMIT_SECONDS + 1)

    body = admin_client.post(TRY).json()

    assert (body["error"], body["cost"]) == ("timeout", 0)
    assert litellm.sent == []
    (event,) = _events(engine)
    assert (event["error_code"], event["cost"], event["cost_notes"]) == ("timeout", 0, [])


def test_istenen_satir_tabloda_yoksa_denenmez(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    with engine.begin() as connection:
        connection.execute(
            delete(model_image_options).where(
                model_image_options.c.model_id == FAKE_IMAGE_MODEL_ID,
                model_image_options.c.aspect == "portrait",
            )
        )
    options = {"aspect": "portrait", "quality": "low"}

    response = admin_client.post(TRY, json={"options": options})

    assert _problem(response) == (422, "image_options_incomplete")
    assert response.json()["rows"] == [options]
    assert litellm.sent == []


@pytest.mark.parametrize(
    ("url", "body", "field"),
    [
        (
            f"/v1/admin/models/{FAKE_MODEL_ID}/try",
            {"options": {"aspect": "square", "quality": "low"}},
            "options",
        ),
        (TRY, {"reasoning_effort": "low"}, "reasoning_effort"),
        (TRY, {"options": {"aspect": "panorama", "quality": "low"}}, None),
        (TRY, {"options": {"aspect": "square", "quality": "low", "style": "x"}}, None),
    ],
)
def test_turune_uymayan_ayar_reddedilir(
    admin_client: TestClient,
    litellm: FakeLiteLLM,
    url: str,
    body: dict[str, Any],
    field: str | None,
) -> None:
    response = admin_client.post(url, json=body)

    assert _problem(response) == (422, "validation_failed")
    if field is not None:
        assert response.json()["errors"] == [{"field": field, "code": "invalid"}]
    assert litellm.sent == []


def test_falda_olan_gorsel_modeli_denenmez(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    with engine.begin() as connection:
        connection.execute(
            update(models).where(models.c.id == FAKE_IMAGE_MODEL_ID).values(gateway="fal")
        )

    assert _problem(admin_client.post(TRY)) == (422, "kind_mismatch")


def test_sure_siniri_bffden_ve_olayin_bekleme_suresinden_kisadir() -> None:
    gateway = (ROOT / "packages/bff/src/gateway.ts").read_text(encoding="utf-8")
    found = re.search(r"FIRST_BYTE_TIMEOUT_MS = ([\d_]+);", gateway)
    assert found is not None
    bff_seconds = int(found.group(1).replace("_", "")) / 1000

    assert try_model.IMAGE_TIME_LIMIT_SECONDS < bff_seconds < RESULT_HOLD.total_seconds()
