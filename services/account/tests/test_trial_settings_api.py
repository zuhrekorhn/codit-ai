"""Misafir ayarının yönetici uçları: gerçek uygulama ve PostgreSQL ile."""

import asyncio
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import yaml
from codit_platform.auth import User, current_user
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, delete, insert, select

from account_service.adapters.tables import audit_logs, metadata, signup_settings, trial_settings
from account_service.config import AccountApiSettings
from account_service.main import create_app

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "openapi" / "account.yaml"
PATH = "/v1/admin/account/trial-settings"
ADMIN = uuid.uuid4()
START = {"is_open": False, "messages_per_device": 1, "messages_per_ip": 10, "daily_cap": 200}
CHANGED = {"is_open": True, "messages_per_device": 3, "messages_per_ip": 30, "daily_cap": 500}


@pytest.fixture
def engine(empty_database_url: str) -> Iterator[Engine]:
    engine = create_engine(empty_database_url)
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(insert(trial_settings).values(START))
        connection.execute(
            insert(signup_settings).values(open_to="everyone", domains=["codit.com"])
        )
    yield engine
    engine.dispose()


@pytest.fixture
def app(settings: AccountApiSettings, engine: Engine, empty_database_url: str) -> FastAPI:
    app = create_app(settings.model_copy(update={"database_url": SecretStr(empty_database_url)}))
    _sign_in(app, "admin")
    return app


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    options = {"loop_factory": asyncio.SelectorEventLoop}
    with TestClient(app, backend_options=options, raise_server_exceptions=False) as client:
        yield client


def _sign_in(app: FastAPI, *roles: str) -> None:
    user = User(ADMIN, frozenset({uuid.uuid4()}), frozenset(roles), second_factor=True)
    app.dependency_overrides[current_user] = lambda: user


def _logs(engine: Engine) -> list[Any]:
    with engine.connect() as connection:
        return list(connection.execute(select(audit_logs)).all())


def test_yonetici_ayari_okur_ve_degistirir(client: TestClient, engine: Engine) -> None:
    assert client.get(PATH).json() == START

    response = client.put(PATH, json=CHANGED)

    assert (response.status_code, response.json()) == (200, CHANGED)
    assert client.get(PATH).json() == CHANGED
    (log,) = _logs(engine)
    assert (log.action, log.actor_user_id, log.target_type) == (
        "trial_settings.updated",
        ADMIN,
        "trial_settings",
    )
    assert (log.before, log.after) == (START, CHANGED)


def test_cevap_sozlesmeye_uyar(client: TestClient) -> None:
    contract = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    schema = contract["components"]["schemas"]["TrialSettings"]

    Draft202012Validator(schema).validate(client.get(PATH).json())


def test_ayar_degisikligi_islem_gecmisinde_gorunur(client: TestClient) -> None:
    client.put(PATH, json=CHANGED)

    def actions(topic: str) -> list[str]:
        params = {"topic": topic}
        body = client.get("/v1/admin/account/audit-logs", params=params).json()
        return [item["action"] for item in body["items"]]

    assert actions("settings") == ["trial_settings.updated"]
    assert actions("users") == []


def test_ayni_deger_kayda_yazilmaz(client: TestClient, engine: Engine) -> None:
    assert client.put(PATH, json=START).status_code == 200
    assert _logs(engine) == []


@pytest.mark.parametrize(
    "change",
    [
        {"messages_per_device": 0},
        {"messages_per_device": 21},
        {"messages_per_ip": 0},
        {"messages_per_ip": 501},
        {"daily_cap": 0},
        {"daily_cap": 5001},
        {"daily_cap": "200"},
        {"is_open": 1},
    ],
)
def test_sinir_disi_deger_422_alir(
    client: TestClient, engine: Engine, change: dict[str, Any]
) -> None:
    assert client.put(PATH, json=START | change).status_code == 422
    assert client.get(PATH).json() == START
    assert _logs(engine) == []


def test_ayar_satiri_yoksa_misafir_varsayilanla_yazamaz(client: TestClient, engine: Engine) -> None:
    with engine.begin() as connection:
        connection.execute(delete(trial_settings))

    body = {"turnstile_token": "gecer", "device_id": str(uuid.uuid4())}
    assert client.post("/v1/trial-sessions", json=body).status_code == 500


@pytest.mark.parametrize("roles", [(), ("moderator",)])
def test_yonetici_olmayan_goremez_ve_degistiremez(
    app: FastAPI, client: TestClient, engine: Engine, roles: tuple[str, ...]
) -> None:
    _sign_in(app, *roles)

    assert client.get(PATH).status_code == 403
    assert client.put(PATH, json=CHANGED).status_code == 403
    assert _logs(engine) == []


def test_site_misafir_ayarini_girissiz_okur(app: FastAPI, client: TestClient) -> None:
    client.put(PATH, json=CHANGED)
    app.dependency_overrides.clear()

    response = client.get("/v1/signup-options")

    assert (response.status_code, response.json()) == (
        200,
        {"is_guest_chat_open": True, "signup_open_to": "everyone", "signup_domains": []},
    )
