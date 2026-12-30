"""Kullanıcı raporu indirmesinin kaydı: gerçek uygulama ve PostgreSQL ile."""

import asyncio
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from codit_platform.auth import User, current_user
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, select

from account_service.adapters.tables import audit_logs, metadata
from account_service.config import AccountApiSettings
from account_service.main import create_app

PATH = "/v1/admin/account/report-downloads"
ADMIN = uuid.uuid4()
DAYS = {"from": "2026-12-01", "to": "2026-12-18"}


@pytest.fixture
def engine(empty_database_url: str) -> Iterator[Engine]:
    engine = create_engine(empty_database_url)
    metadata.create_all(engine)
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


def test_indirenin_kim_oldugu_ve_tarih_araligi_yazilir(client: TestClient, engine: Engine) -> None:
    assert client.post(PATH, json=DAYS).status_code == 204

    (log,) = _logs(engine)
    assert (log.action, log.actor_user_id, log.actor_roles) == (
        "user_report.downloaded",
        ADMIN,
        ["admin"],
    )
    assert (log.target_type, log.before, log.after) == ("user_report", None, DAYS)


def test_her_indirme_ayri_yazilir_ve_kendi_konusunda_gorunur(client: TestClient) -> None:
    for _ in range(2):
        client.post(PATH, json=DAYS)

    def actions(topic: str) -> list[str]:
        params = {"topic": topic}
        body = client.get("/v1/admin/account/audit-logs", params=params).json()
        return [item["action"] for item in body["items"]]

    assert actions("reports") == ["user_report.downloaded"] * 2
    assert actions("users") == []


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"from": "2026-12-01"},
        {"from": "dün", "to": "2026-12-18"},
        {"from": "2026-12-19", "to": "2026-12-18"},
    ],
)
def test_bozuk_aralik_422_alir(client: TestClient, engine: Engine, body: dict[str, str]) -> None:
    response = client.post(PATH, json=body)

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
    assert _logs(engine) == []


def test_admin_olmayan_yazamaz(app: FastAPI, client: TestClient, engine: Engine) -> None:
    _sign_in(app, "user", "moderator")

    assert client.post(PATH, json=DAYS).status_code == 403
    assert _logs(engine) == []


def test_kayit_yazilamazsa_basari_donmez(client: TestClient, engine: Engine) -> None:
    audit_logs.drop(engine)

    assert client.post(PATH, json=DAYS).status_code == 500
