"""/v1/me uçları: gerçek uygulama ve PostgreSQL ile, yalnızca giriş yapan kişi taklit edilir.

Cevaplar contracts/openapi/account.yaml'daki şemalara göre denetlenir.
"""

import asyncio
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
import yaml
from codit_platform.auth import Identity, User, current_identity, current_user
from codit_platform.problems import ProblemError
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from pydantic import SecretStr
from sqlalchemy import create_engine, func, insert, select, update

from account_service.adapters.tables import (
    metadata,
    outbox,
    signup_settings,
    trial_sessions,
    users,
)
from account_service.adapters.trial_tokens import SignedTrialTokens
from account_service.config import AccountApiSettings
from account_service.main import create_app

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "openapi" / "account.yaml"


@pytest.fixture
def database_url(empty_database_url: str) -> str:
    engine = create_engine(empty_database_url)
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(insert(signup_settings).values(open_to="everyone", domains=[]))
    engine.dispose()
    return empty_database_url


class Keycloak:
    """Sahte Keycloak. status 503 olursa kullanıcı kaydı güncellenemez."""

    def __init__(self) -> None:
        self.status = 204
        self.read_status = 200
        self.email = "ayse@codit.test"
        self.attributes: dict[str, list[str]] = {}
        self.updates: list[dict[str, Any]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/token"):
            return httpx2.Response(200, json={"access_token": "t-1", "expires_in": 300})
        if request.method == "GET":
            return httpx2.Response(
                self.read_status,
                json={
                    "email": self.email,
                    "emailVerified": True,
                    "attributes": self.attributes,
                },
            )
        self.updates.append(json.loads(request.content)["attributes"])
        return httpx2.Response(self.status)


@pytest.fixture
def keycloak() -> Keycloak:
    return Keycloak()


@pytest.fixture
def app(settings: AccountApiSettings, database_url: str, keycloak: Keycloak) -> FastAPI:
    app = create_app(
        settings.model_copy(update={"database_url": SecretStr(database_url)}),
        keycloak_transport=httpx2.MockTransport(keycloak),
    )
    app.dependency_overrides[current_identity] = lambda: Identity("kc-1", "Ayşe Yılmaz")
    app.dependency_overrides[current_user] = lambda: User(uuid.uuid4(), frozenset(), frozenset())
    return app


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    options = {"loop_factory": asyncio.SelectorEventLoop}
    with TestClient(app, backend_options=options) as client:
        yield client


TERMS = {"consent_type": "terms", "document_version": "v1", "granted": True}
NOTICE = {"consent_type": "privacy_notice", "document_version": "v1", "granted": True}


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


def test_eksik_onaylar_profilde_gorunur(client: TestClient) -> None:
    opened = client.post("/v1/me").json()
    assert opened["consents_required"] == ["terms", "privacy_notice"]

    client.post("/v1/me/consents", json={"consents": [TERMS]})

    assert client.get("/v1/me").json()["consents_required"] == ["privacy_notice"]
    assert client.post("/v1/me").json()["consents_required"] == ["privacy_notice"]


def test_onaylar_kaydedilir_ve_okunur(client: TestClient) -> None:
    client.post("/v1/me")

    response = client.post("/v1/me/consents", json={"consents": [TERMS, NOTICE]})

    assert response.status_code == 201
    assert response.json() == client.get("/v1/me/consents").json()
    items = response.json()["items"]
    for item in items:
        _assert_matches("ConsentState", item)
    assert [(i["consent_type"], i["required"], i["document_version"]) for i in items] == [
        ("terms", True, "v1"),
        ("privacy_notice", True, "v1"),
        ("product_improvement", False, None),
        ("marketing", False, None),
    ]


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"document_version": "v0"}, "outdated_document_version"),
        ({"granted": False}, "required_consent_cannot_be_revoked"),
    ],
)
def test_gecersiz_karar_422_alir(client: TestClient, change: dict[str, Any], code: str) -> None:
    client.post("/v1/me")

    response = client.post("/v1/me/consents", json={"consents": [TERMS | change]})

    assert (response.status_code, response.json()["code"]) == (422, code)


def test_sorulmayan_tur_listedeki_yeriyle_reddedilir(client: TestClient) -> None:
    client.post("/v1/me")
    not_asked = TERMS | {"consent_type": "cross_border_transfer"}

    response = client.post("/v1/me/consents", json={"consents": [TERMS, not_asked]})

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
    assert response.json()["errors"] == [{"field": "consents[1].consent_type", "code": "invalid"}]


def test_profili_olmayan_kisi_once_profilini_acmaya_yonlendirilir(client: TestClient) -> None:
    response = client.get("/v1/me")

    assert (response.status_code, response.json()["code"]) == (401, "profile_required")


def test_uid_olmayan_token_yalnizca_profil_acabilir(app: FastAPI, client: TestClient) -> None:
    def without_uid() -> User:
        raise ProblemError(401, "profile_required")

    app.dependency_overrides[current_user] = without_uid

    assert client.post("/v1/me").status_code == 201
    assert client.get("/v1/me").json()["code"] == "profile_required"


ENDPOINTS = [
    ("GET", "/v1/me"),
    ("POST", "/v1/me"),
    ("GET", "/v1/me/consents"),
    ("POST", "/v1/me/consents"),
]


@pytest.mark.parametrize(("method", "path"), ENDPOINTS)
def test_silinmis_hesap_409_alir(
    client: TestClient, database_url: str, method: str, path: str
) -> None:
    client.post("/v1/me")
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(update(users).values(deleted_at=func.now()))
    engine.dispose()

    response = client.request(method, path, json={"consents": [TERMS]})

    assert (response.status_code, response.json()["code"]) == (409, "account_deleted")


@pytest.mark.parametrize(("method", "path"), ENDPOINTS)
def test_token_olmadan_girilmez(settings: AccountApiSettings, method: str, path: str) -> None:
    response = TestClient(create_app(settings)).request(method, path, json={"consents": [TERMS]})

    assert (response.status_code, response.json()["code"]) == (401, "unauthenticated")


def test_kimlikler_keycloaka_yazilir(client: TestClient, keycloak: Keycloak) -> None:
    body = client.post("/v1/me").json()

    assert keycloak.updates == [
        {"uid": [body["user"]["id"]], "wids": [body["workspaces"][0]["id"]], "consents": []}
    ]


def test_onaylar_keycloaka_yazilir(client: TestClient, keycloak: Keycloak) -> None:
    client.post("/v1/me")

    client.post("/v1/me/consents", json={"consents": [TERMS, NOTICE]})

    assert keycloak.updates[-1]["consents"] == ["privacy_notice:v1", "terms:v1"]


def test_kayit_formunda_onay_veren_kullaniciya_yeniden_sorulmaz(
    client: TestClient, keycloak: Keycloak
) -> None:
    keycloak.attributes = {"signup_terms": ["v1"], "signup_privacy_notice": ["v1"]}

    assert client.post("/v1/me").json()["consents_required"] == []

    assert keycloak.updates[-1]["consents"] == ["privacy_notice:v1", "terms:v1"]
    saved = {item["consent_type"]: item for item in client.get("/v1/me/consents").json()["items"]}
    assert saved["terms"]["granted"] is True
    assert saved["terms"]["updated_at"] is not None


def test_onay_keycloaka_yazilamazsa_503_profil_acilisinda_yazilir(
    client: TestClient, keycloak: Keycloak
) -> None:
    client.post("/v1/me")
    keycloak.status = 503
    response = client.post("/v1/me/consents", json={"consents": [TERMS, NOTICE]})
    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")

    keycloak.status = 204
    response = client.post("/v1/me")

    assert (response.status_code, response.json()["consents_required"]) == (200, [])
    assert keycloak.updates[-1]["consents"] == ["privacy_notice:v1", "terms:v1"]


def test_keycloaka_yazilamazsa_503_sonraki_deneme_200(
    client: TestClient, keycloak: Keycloak
) -> None:
    keycloak.status = 503
    response = client.post("/v1/me")
    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")

    keycloak.status = 204
    assert client.post("/v1/me").status_code == 200


class Guest:
    """Üye olmadan yazmış bir ziyaretçi: deneme oturumu ve misafir token'ı."""

    def __init__(self, settings: AccountApiSettings, database_url: str, age: timedelta) -> None:
        self.session_id = uuid.uuid4()
        opened = datetime.now(UTC) - age
        tokens = SignedTrialTokens(settings.trial_signing_keys)
        token = tokens.issue(self.session_id, opened, opened + timedelta(days=7))
        self.headers = {"X-Trial-Token": token}
        engine = create_engine(database_url)
        with engine.begin() as connection:
            row = {"id": self.session_id, "ip_hash": "ip", "device_hash": "cihaz"}
            connection.execute(insert(trial_sessions).values(**row))
        engine.dispose()


@pytest.fixture
def guest(settings: AccountApiSettings, database_url: str) -> Guest:
    return Guest(settings, database_url, timedelta())


def _scalar(database_url: str, query: Any) -> Any:
    engine = create_engine(database_url)
    with engine.connect() as connection:
        value = connection.execute(query).scalar_one()
    engine.dispose()
    return value


def test_misafir_uye_olunca_oturumu_hesabina_baglanir(
    client: TestClient, guest: Guest, database_url: str
) -> None:
    response = client.post("/v1/me", headers=guest.headers)

    assert response.status_code == 201
    assert response.json()["claimed_trial_session_id"] == str(guest.session_id)
    _assert_matches("CreateProfileResult", response.json())
    owner = _scalar(database_url, select(trial_sessions.c.user_id))
    assert str(owner) == response.json()["user"]["id"]
    # chat, sayfa kapanırsa sohbeti bu olayla bağlar.
    event = _scalar(database_url, select(outbox.c.payload))
    assert event["trial_session_id"] == str(guest.session_id)


def test_uye_misafirken_yazip_giris_yaparsa_oturumu_baglanir(
    client: TestClient, guest: Guest
) -> None:
    client.post("/v1/me")

    # 503'ten sonra yeniden denenen giriş de aynı cevabı almalı.
    answers = [client.post("/v1/me", headers=guest.headers) for _ in range(2)]

    assert [a.status_code for a in answers] == [200, 200]
    assert {a.json()["claimed_trial_session_id"] for a in answers} == {str(guest.session_id)}


def test_baskasina_baglanmis_oturum_alinamaz(
    app: FastAPI, client: TestClient, guest: Guest
) -> None:
    client.post("/v1/me", headers=guest.headers)
    app.dependency_overrides[current_identity] = lambda: Identity("kc-2", "Mehmet")

    for status_code in (201, 200):
        response = client.post("/v1/me", headers=guest.headers)
        assert response.status_code == status_code
        assert response.json()["claimed_trial_session_id"] is None


def test_gecersiz_misafir_tokeni_girisi_engellemez(
    client: TestClient, settings: AccountApiSettings, database_url: str
) -> None:
    expired = Guest(settings, database_url, timedelta(days=8)).headers["X-Trial-Token"]
    forged = SignedTrialTokens(SecretStr("tk1=" + "B" * 42 + "E=")).issue(
        uuid.uuid4(), datetime.now(UTC), datetime.now(UTC) + timedelta(days=1)
    )

    for token in (expired, forged, "bozuk", client.headers["user-agent"]):
        response = client.post("/v1/me", headers={"X-Trial-Token": token})
        assert response.status_code in (200, 201)
        assert response.json()["claimed_trial_session_id"] is None


def _restrict(database_url: str) -> None:
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(
            update(signup_settings).values(open_to="domains", domains=["codit.test"])
        )
    engine.dispose()


def test_uyelik_alan_adina_kapaliysa_403_doner(
    client: TestClient, database_url: str, keycloak: Keycloak
) -> None:
    _restrict(database_url)
    keycloak.email = "ayse@baska.test"

    response = client.post("/v1/me")

    assert (response.status_code, response.json()["code"]) == (403, "signup_not_allowed")
    assert keycloak.updates == []


def test_alan_adi_uyan_kisi_uye_olur(client: TestClient, database_url: str) -> None:
    _restrict(database_url)

    assert client.post("/v1/me").status_code == 201


def test_adres_okunamazsa_kisi_reddedilmez_503_alir(
    client: TestClient, database_url: str, keycloak: Keycloak
) -> None:
    _restrict(database_url)
    keycloak.read_status = 500

    assert client.post("/v1/me").status_code == 503
