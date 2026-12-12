"""/v1/me uçları: gerçek uygulama ve PostgreSQL ile, yalnızca giriş yapan kişi taklit edilir.

Cevaplar contracts/openapi/account.yaml'daki şemalara göre denetlenir.
"""

import asyncio
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from codit_platform.auth import Identity, User, current_identity, current_user
from codit_platform.problems import ProblemError
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from pydantic import SecretStr
from sqlalchemy import create_engine, func, update

from account_service.adapters.tables import metadata, users
from account_service.config import AccountApiSettings
from account_service.main import create_app

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "openapi" / "account.yaml"


@pytest.fixture
def database_url(empty_database_url: str) -> str:
    engine = create_engine(empty_database_url)
    metadata.create_all(engine)
    engine.dispose()
    return empty_database_url


@pytest.fixture
def app(settings: AccountApiSettings, database_url: str) -> FastAPI:
    app = create_app(settings.model_copy(update={"database_url": SecretStr(database_url)}))
    app.dependency_overrides[current_identity] = lambda: Identity("kc-1", "Ayşe Yılmaz")
    app.dependency_overrides[current_user] = lambda: User(uuid.uuid4(), frozenset(), frozenset())
    return app


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    options = {"loop_factory": asyncio.SelectorEventLoop}
    with TestClient(app, backend_options=options) as client:
        yield client


def _assert_matches(schema: str, body: Any) -> None:
    contract = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    root = {"$ref": f"#/components/schemas/{schema}", "components": contract["components"]}
    checker = Draft202012Validator.FORMAT_CHECKER
    assert list(Draft202012Validator(root, format_checker=checker).iter_errors(body)) == []


def test_ilk_giris_profili_acar(client: TestClient) -> None:
    response = client.post("/v1/me")

    assert response.status_code == 201
    body = response.json()
    _assert_matches("CreateProfileResult", body)
    assert body["user"]["display_name"] == "Ayşe Yılmaz"
    assert [(w["name"], w["kind"], w["role"]) for w in body["workspaces"]] == [
        ("Kişisel alan", "personal", "owner")
    ]
    assert body["claimed_trial_session_id"] is None


def test_sonraki_giris_ayni_profili_200_ile_doner(client: TestClient) -> None:
    first = client.post("/v1/me")
    second = client.post("/v1/me")

    assert second.status_code == 200
    assert second.json() == first.json()


def test_profil_okunur(client: TestClient) -> None:
    opened = client.post("/v1/me").json()

    response = client.get("/v1/me")

    assert response.status_code == 200
    _assert_matches("Me", response.json())
    assert response.json()["user"] == opened["user"]
    assert response.json()["workspaces"] == opened["workspaces"]


def test_profili_olmayan_kisi_once_profilini_acmaya_yonlendirilir(client: TestClient) -> None:
    response = client.get("/v1/me")

    assert (response.status_code, response.json()["code"]) == (401, "profile_required")


def test_uid_olmayan_token_yalnizca_profil_acabilir(app: FastAPI, client: TestClient) -> None:
    def without_uid() -> User:
        raise ProblemError(401, "profile_required")

    app.dependency_overrides[current_user] = without_uid

    assert client.post("/v1/me").status_code == 201
    assert client.get("/v1/me").json()["code"] == "profile_required"


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_silinmis_hesap_409_alir(client: TestClient, database_url: str, method: str) -> None:
    client.post("/v1/me")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(update(users).values(deleted_at=func.now()))
    engine.dispose()

    response = client.request(method, "/v1/me")

    assert (response.status_code, response.json()["code"]) == (409, "account_deleted")


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_token_olmadan_girilmez(settings: AccountApiSettings, method: str) -> None:
    response = TestClient(create_app(settings)).request(method, "/v1/me")

    assert (response.status_code, response.json()["code"]) == (401, "unauthenticated")
