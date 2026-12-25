"""POST /internal/media/estimate: gerçek uygulama ve PostgreSQL ile.

Modeller admin uçlarıyla kurulur, tahmini media-jobs ister. Yalnızca token'ın imza kontrolü
taklit edilir. Cevap contracts/openapi/model.yaml'a göre denetlenir.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from referencing import Registry
from referencing.jsonschema import DRAFT202012
from sqlalchemy import Engine, delete, update

from model_service.adapters.tables import model_image_options, model_prices, routing_rules
from model_service.seed import FAKE_MODEL_ID

pytestmark = pytest.mark.usefixtures("seeded")
CONTRACTS = Path(__file__).resolve().parents[3] / "contracts" / "openapi"
URL = "/internal/media/estimate"
MODELS = "/v1/admin/models"
NO_PRICE: dict[str, Any] = {
    "input_per_mtok": None,
    "output_per_mtok": None,
    "cache_read_per_mtok": None,
    "cache_write_per_mtok": None,
    "unit": None,
    "unit_price": None,
}
# 1 milyon token 5 $ ve 30 $, USD mikro-cent.
TOKEN_PRICE = NO_PRICE | {"input_per_mtok": 500_000_000, "output_per_mtok": 3_000_000_000}
TOKEN_PRICED: dict[str, Any] = {
    "code": "gpt-image",
    "display_name": "GPT Image",
    "provider": "openai",
    "gateway": "litellm",
    "gateway_model_name": "openai/gpt-image-2.6-flare",
    "kind": "image",
    "capabilities": [],
    "context_window": None,
    "max_output_tokens": None,
    "price": TOKEN_PRICE,
}
UNIT_PRICED: dict[str, Any] = TOKEN_PRICED | {
    "code": "flux",
    "provider": "fal",
    "gateway": "fal",
    "gateway_model_name": "fal-ai/flux",
    "price": NO_PRICE | {"unit": "image", "unit_price": 4_000_000},
}
SIZES = {"square": (1024, 1024), "landscape": (1536, 1024), "portrait": (1024, 1536)}
TOKENS = {"low": 272, "medium": 1056}


def _table(*, tokens: bool) -> list[dict[str, Any]]:
    return [
        {
            "aspect": aspect,
            "quality": quality,
            "width": width,
            "height": height,
            "expected_output_tokens": TOKENS[quality] if tokens else None,
            "measured": tokens,
        }
        for aspect, (width, height) in SIZES.items()
        for quality in TOKENS
    ]


def _open(admin: TestClient, body: dict[str, Any], *, rule: bool = False) -> str:
    """Modeli ekler, tablosunu yazar ve açar. rule: image kuralı da bu modeli gösterir."""
    model_id = str(admin.post(MODELS, json=body).json()["id"])
    table = _table(tokens=body["gateway"] == "litellm")
    assert admin.put(f"{MODELS}/{model_id}/image-options", json={"image_options": table}).is_success
    assert admin.post(f"{MODELS}/{model_id}/activate").is_success
    if rule:
        target = {"primary_model_id": model_id, "fallback_model_id": None}
        assert admin.put("/v1/admin/routing-rules/image", json=target).is_success
    return model_id


class _MediaJobsVerifier:
    async def verify(self, token: str) -> dict[str, Any]:
        return {"azp": "media-jobs"}


@pytest.fixture
def token_priced(admin_client: TestClient) -> str:
    """Açık, image kuralındaki, token fiyatlı görsel modeli."""
    return _open(admin_client, TOKEN_PRICED, rule=True)


@pytest.fixture
def media_jobs(admin_app: FastAPI, admin_client: TestClient) -> TestClient:
    """media-jobs olarak çağıran istemci. Modeller kurulduktan sonra istenmelidir."""
    admin_app.state.token_verifier = _MediaJobsVerifier()
    return admin_client


def _body(model_id: str | None = None, **changes: Any) -> dict[str, Any]:
    options = {"aspect": "square", "quality": "medium"}
    return {"kind": "image", "model_id": model_id, "options": options} | changes


def _validate(answer: dict[str, Any]) -> None:
    registry: Registry[Any] = Registry().with_resources(
        (
            f"https://contracts/{name}",
            DRAFT202012.create_resource(yaml.safe_load(path.read_text(encoding="utf-8"))),
        )
        for name, path in ((p.name, p) for p in CONTRACTS.glob("*.yaml"))
    )
    schema = {"$ref": "https://contracts/model.yaml#/components/schemas/MediaCost"}
    checker = Draft202012Validator.FORMAT_CHECKER
    Draft202012Validator(schema, registry=registry, format_checker=checker).validate(answer)


def _problem(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def test_kuraldaki_modelin_fiyat_kopyasi_ve_tutarlari_doner(
    token_priced: str, media_jobs: TestClient
) -> None:
    response = media_jobs.post(URL, json=_body(prompt_bytes=150))

    assert response.status_code == 200, response.text
    _validate(response.json())
    assert response.json() == {
        "model_id": token_priced,
        "gateway_model_name": "openai/gpt-image-2.6-flare",
        "key_id": None,
        "kind": "image",
        "options": {"aspect": "square", "quality": "medium"},
        "size": "1024x1024",
        "width": 1024,
        "height": 1024,
        "pricing": "token",
        "input_per_mtok": 500_000_000,
        "output_per_mtok": 3_000_000_000,
        "unit": None,
        "unit_price": None,
        "expected_output_tokens": 1056,
        "measured": True,
        "estimated_input_tokens": 200,
        "typical_input_tokens": 200,
        # 200 x 500.000.000 + 1.056 x 3.000.000.000 = 3.268.000.000.000, 1 milyona bölünür.
        "estimated_cost": 3_268_000,
        "typical_cost": 3_268_000,
    }


@pytest.mark.parametrize(
    ("prompt_bytes", "estimated_input", "typical_input", "estimated_cost", "typical_cost"),
    [
        # Metin yazılmadan önceki tahmin: en uzun metin, 16.000 + 50.
        (None, 16_050, 200, 11_193_000, 3_268_000),
        (1, 51, 51, 3_193_500, 3_193_500),
        (16_000, 16_050, 200, 11_193_000, 3_268_000),
    ],
)
def test_giris_tokeni_metnin_baytindan_hesaplanir(
    token_priced: str,
    media_jobs: TestClient,
    prompt_bytes: int | None,
    estimated_input: int,
    typical_input: int,
    estimated_cost: int,
    typical_cost: int,
) -> None:
    body = _body() if prompt_bytes is None else _body(prompt_bytes=prompt_bytes)

    answer = media_jobs.post(URL, json=body).json()

    assert (answer["estimated_input_tokens"], answer["typical_input_tokens"]) == (
        estimated_input,
        typical_input,
    )
    assert (answer["estimated_cost"], answer["typical_cost"]) == (estimated_cost, typical_cost)


def test_istenen_oran_ve_kalitenin_satiri_kullanilir(
    token_priced: str, media_jobs: TestClient
) -> None:
    body = _body(options={"aspect": "portrait", "quality": "low"}, prompt_bytes=150)

    answer = media_jobs.post(URL, json=body).json()

    assert (answer["size"], answer["width"], answer["height"]) == ("1024x1536", 1024, 1536)
    assert answer["expected_output_tokens"] == 272
    # 200 x 500.000.000 + 272 x 3.000.000.000
    assert answer["estimated_cost"] == 916_000


def test_secilen_model_kuraldakinin_yerine_kullanilir(
    admin_client: TestClient, admin_app: FastAPI, token_priced: str
) -> None:
    flux = _open(admin_client, UNIT_PRICED)
    admin_app.state.token_verifier = _MediaJobsVerifier()

    response = admin_client.post(URL, json=_body(flux, prompt_bytes=150))

    _validate(response.json())
    answer = response.json()
    assert answer["model_id"] == flux
    assert {key: answer[key] for key in ("pricing", "unit", "unit_price", "measured")} == {
        "pricing": "unit",
        "unit": "image",
        "unit_price": 4_000_000,
        "measured": False,
    }
    assert [answer[key] for key in ("input_per_mtok", "expected_output_tokens")] == [None, None]
    assert [answer[key] for key in ("estimated_input_tokens", "typical_input_tokens")] == [
        None,
        None,
    ]
    assert (answer["estimated_cost"], answer["typical_cost"]) == (4_000_000, 4_000_000)


def test_ileride_baslayacak_fiyat_kullanilmaz(
    admin_client: TestClient, token_priced: str, media_jobs: TestClient
) -> None:
    later = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    price = TOKEN_PRICE | {"input_per_mtok": 1, "output_per_mtok": 1, "valid_from": later}
    admin_client.post(f"{MODELS}/{token_priced}/prices", json=price)

    answer = media_jobs.post(URL, json=_body(prompt_bytes=150)).json()

    assert answer["input_per_mtok"] == 500_000_000


def _not_available(
    client: TestClient, caplog: pytest.LogCaptureFixture, body: dict[str, Any], reason: str
) -> None:
    with caplog.at_level(logging.WARNING, logger="model_service.api.media"):
        response = client.post(URL, json=body)

    assert _problem(response) == (422, "model_not_available")
    assert [record.__dict__.get("reason") for record in caplog.records] == [reason]


def test_kural_yoksa_model_kullanilamaz(
    media_jobs: TestClient, engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    with engine.begin() as connection:
        connection.execute(delete(routing_rules).where(routing_rules.c.task_type == "image"))

    _not_available(media_jobs, caplog, _body(), "no_rule")


def test_olmayan_model_kullanilamaz(
    media_jobs: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    _not_available(media_jobs, caplog, _body(str(uuid.uuid4())), "missing")


def test_metin_modeli_kullanilamaz(
    media_jobs: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    _not_available(media_jobs, caplog, _body(str(FAKE_MODEL_ID)), "not_image")


def test_acik_olmayan_model_kullanilamaz(
    admin_client: TestClient, admin_app: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    flux = str(admin_client.post(MODELS, json=UNIT_PRICED).json()["id"])
    admin_app.state.token_verifier = _MediaJobsVerifier()

    _not_available(admin_client, caplog, _body(flux), "inactive")


def test_baslamis_fiyati_olmayan_model_kullanilamaz(
    token_priced: str, media_jobs: TestClient, engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    later = datetime.now(UTC) + timedelta(days=1)
    with engine.begin() as connection:
        connection.execute(update(model_prices).values(valid_from=later))

    _not_available(media_jobs, caplog, _body(), "no_price")


def test_boyut_satiri_olmayan_model_kullanilamaz(
    token_priced: str, media_jobs: TestClient, engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    with engine.begin() as connection:
        connection.execute(
            delete(model_image_options).where(model_image_options.c.quality == "medium")
        )

    _not_available(media_jobs, caplog, _body(), "no_option")


@pytest.mark.parametrize(
    "body",
    [
        _body(prompt_bytes=0),
        _body(prompt_bytes=16_001),
        _body(prompt_bytes=None),
        _body(kind="video"),
        _body(options={"aspect": "panorama", "quality": "low"}),
        _body(options={"aspect": "square", "quality": "low", "style": "x"}),
        _body(extra=1),
        {"kind": "image", "options": {"aspect": "square", "quality": "low"}},
    ],
)
def test_gecersiz_istek_reddedilir(
    token_priced: str, media_jobs: TestClient, body: dict[str, Any]
) -> None:
    assert _problem(media_jobs.post(URL, json=body)) == (422, "validation_failed")


def test_yalnizca_media_jobs_cagirabilir(admin_client: TestClient) -> None:
    # admin_client kullanıcı token'ı taşır.
    assert _problem(admin_client.post(URL, json=_body())) == (403, "forbidden")
