"""POST /internal/completions/estimate: gerçek uygulama, PostgreSQL ve başlangıç verisi ile.

Yalnızca token'ın imza kontrolü taklit edilir. Cevap contracts/openapi/model.yaml'a göre denetlenir.
"""

import asyncio
import logging
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from pydantic import SecretStr
from sqlalchemy import create_engine, delete, insert

from model_service.adapters.tables import metadata, routing_rules
from model_service.config import ModelApiSettings
from model_service.main import create_app
from model_service.seed import FAKE_MODEL_ID, FAKE_MODELS, seed

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "openapi" / "model.yaml"
URL = "/internal/completions/estimate"


class FakeVerifier:
    """İmzayı geçerli sayar ve token'da bu bilgilerin yazdığını söyler."""

    def __init__(self, claims: dict[str, Any]) -> None:
        self._claims = claims

    async def verify(self, token: str) -> dict[str, Any]:
        return self._claims


@pytest.fixture
def database_url(empty_database_url: str) -> str:
    engine = create_engine(empty_database_url)
    with engine.begin() as connection:
        metadata.create_all(connection)
        seed(connection)
    engine.dispose()
    return empty_database_url


@pytest.fixture
def app(settings: ModelApiSettings, database_url: str) -> FastAPI:
    app = create_app(settings.model_copy(update={"database_url": SecretStr(database_url)}))
    app.state.token_verifier = FakeVerifier({"azp": "chat"})
    return app


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    options = {"loop_factory": asyncio.SelectorEventLoop}
    headers = {"Authorization": "Bearer t-1"}
    with TestClient(app, backend_options=options, headers=headers) as client:
        yield client


def _body(*texts: str, **changes: Any) -> dict[str, Any]:
    message = {"role": "user", "content": [{"type": "text", "text": t} for t in texts or ("abcd",)]}
    body = {
        "message_id": str(uuid.uuid4()),
        "selection_mode": "auto",
        "requested_model_id": None,
        "messages": [message],
    }
    return body | changes


def test_otomatik_secim_tahmini_doner(client: TestClient) -> None:
    response = client.post(URL, json=_body())

    assert response.status_code == 200
    contract = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    operation = contract["paths"][URL]["post"]
    schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
    root = schema | {"components": contract["components"]}
    Draft202012Validator(root, format_checker=Draft202012Validator.FORMAT_CHECKER).validate(
        response.json()
    )
    assert response.json() == {
        # 512 x 300 + 4.096 x 1.500 = 153.600 + 6.144.000
        "estimated_cost": 6_297_600,
        "max_output_tokens": 4_096,
        "selection": {
            "selection_mode": "auto",
            "requested_model_id": None,
            "primary_model_id": str(FAKE_MODEL_ID),
            "fallback_model_id": None,
            "task_type": None,
            "classifier_version": "none",
            "web_search": False,
        },
        "web_search_off": None,
    }


def test_aranamayan_modelde_nedeni_doner(client: TestClient) -> None:
    # Başlangıç verisindeki promptun arama bölümü yoktur.
    answer = client.post(URL, json=_body(web_search=True)).json()

    assert (answer["selection"]["web_search"], answer["web_search_off"]) == (False, "unavailable")


def test_tutar_siniri_cevabi_kisaltir(client: TestClient) -> None:
    # 512 x 300 = 153.600. Kalan 3.000.000, 1.500'den 2.000 token eder.
    answer = client.post(URL, json=_body(max_cost=3_153_600)).json()

    assert (answer["max_output_tokens"], answer["estimated_cost"]) == (2_000, 3_153_600)


def test_tutar_en_kisa_cevaba_yetmiyorsa_422_doner(client: TestClient) -> None:
    response = client.post(URL, json=_body(max_cost=1_000_000))

    assert (response.status_code, response.json()["code"]) == (422, "cost_limit_too_low")


def test_istenen_uzunluk_tahmine_girer(client: TestClient) -> None:
    assert client.post(URL, json=_body(max_output_tokens=10)).json()["estimated_cost"] == 168_600


def test_mesajin_butun_parcalari_sayilir(client: TestClient) -> None:
    # İki parça toplam 8 bayt: 514 x 300 + 6.144.000.
    assert client.post(URL, json=_body("abcd", "abcd")).json()["estimated_cost"] == 6_298_200


def test_elle_secilen_model_cevapta_yazar(client: TestClient) -> None:
    body = _body(selection_mode="manual", requested_model_id=str(FAKE_MODEL_ID))

    selection = client.post(URL, json=body).json()["selection"]

    assert selection["requested_model_id"] == str(FAKE_MODEL_ID)


def test_olmayan_model_422_alir(client: TestClient) -> None:
    body = _body(selection_mode="manual", requested_model_id=str(uuid.uuid4()))

    response = client.post(URL, json=body)

    assert (response.status_code, response.json()["code"]) == (422, "model_not_available")


def test_sigmayan_gecmis_422_alir(client: TestClient) -> None:
    response = client.post(URL, json=_body("a" * 256_000))

    assert (response.status_code, response.json()["code"]) == (422, "context_too_long")


def test_gorseli_okuyamayan_model_422_alir(client: TestClient) -> None:
    photo = {"type": "image", "width": 640, "height": 480, "content_type": None, "data": None}
    body = _body()
    body["messages"][0]["content"].append(photo)

    response = client.post(URL, json=body)

    assert (response.status_code, response.json()["code"]) == (422, "model_cannot_see_images")


def test_turu_bilinmeyen_gorselin_icerigi_kabul_edilmez(client: TestClient) -> None:
    photo = {"type": "image", "width": 640, "height": 480, "content_type": None, "data": "QUJD"}
    body = _body()
    body["messages"][0]["content"].append(photo)

    response = client.post(URL, json=body)

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
    assert "QUJD" not in response.text


def test_kural_yoksa_503_doner_ve_log_yazilir(
    client: TestClient, database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(delete(routing_rules))
    engine.dispose()

    with caplog.at_level(logging.ERROR):
        response = client.post(URL, json=_body("gizli mesaj"))

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")
    assert "routing.unavailable" in [record.message for record in caplog.records]
    assert "gizli mesaj" not in caplog.text


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"selection_mode": "manual"}, "requested_model_id"),
        ({"requested_model_id": str(FAKE_MODEL_ID)}, "requested_model_id"),
        (
            {"selection_mode": "trial", "requested_model_id": str(FAKE_MODEL_ID)},
            "requested_model_id",
        ),
        ({"messages": []}, "messages"),
        ({"messages": [{"role": "system", "content": []}]}, "messages[0].role"),
    ],
)
def test_gecersiz_istek_hangi_alanin_yanlis_oldugunu_soyler(
    client: TestClient, changes: dict[str, Any], field: str
) -> None:
    response = client.post(URL, json=_body(**changes))

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
    assert [error["field"] for error in response.json()["errors"]] == [field]


@pytest.mark.parametrize(
    "claims",
    [{"azp": "media-jobs"}, {"azp": "chat", "roles": ["admin"]}],
    ids=["baska servis", "kullanici"],
)
def test_chat_disindakiler_403_alir(
    app: FastAPI, client: TestClient, claims: dict[str, Any]
) -> None:
    app.state.token_verifier = FakeVerifier(claims)

    response = client.post(URL, json=_body())

    assert (response.status_code, response.json()["code"]) == (403, "forbidden")


def test_token_olmadan_girilmez(settings: ModelApiSettings) -> None:
    response = TestClient(create_app(settings)).post(URL, json=_body())

    assert (response.status_code, response.json()["code"]) == (401, "unauthenticated")


def test_gorev_turu_secime_konur_ve_modeli_degistirmez(client: TestClient) -> None:
    plain = client.post(URL, json=_body()).json()
    guess = {"task_type": "yeni_tur", "classifier_version": "llm-v9"}

    # Tanınmayan tür de kabul edilir, yoksa kullanıcı cevap alamazdı.
    response = client.post(URL, json=_body() | guess)

    assert response.status_code == 200
    assert response.json() == plain | {"selection": plain["selection"] | guess}


def test_turun_kurali_modeli_secer(client: TestClient, database_url: str) -> None:
    other = FAKE_MODELS[1].id
    rule = {"id": uuid.uuid4(), "task_type": "coding", "updated_by": uuid.uuid4()}
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(insert(routing_rules).values(**rule, primary_model_id=other))
    engine.dispose()

    def chosen(**changes: Any) -> str:
        response = client.post(URL, json=_body(**changes))
        assert response.status_code == 200
        return str(response.json()["selection"]["primary_model_id"])

    assert chosen(task_type="coding") == str(other)
    assert chosen(task_type="math", earlier_task_types=[None, "coding"]) == str(other)
    assert chosen(task_type="coding", ignore_task_rules=True) == str(FAKE_MODEL_ID)
