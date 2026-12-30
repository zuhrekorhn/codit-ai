"""Üyelik kuralının uçları ve alan adı karşılaştırması."""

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
from sqlalchemy import Engine, create_engine, insert, select

from account_service.adapters.tables import (
    audit_logs,
    metadata,
    signup_settings,
    trial_settings,
)
from account_service.config import AccountApiSettings
from account_service.domain.signup import OpenTo, SignupRule, normalize_domain
from account_service.main import create_app

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "openapi" / "account.yaml"
PATH = "/v1/admin/account/signup-settings"
ADMIN = uuid.uuid4()
START = {"open_to": "everyone", "domains": []}
CODIT = {"open_to": "domains", "domains": ["codit.com"]}


@pytest.fixture
def engine(empty_database_url: str) -> Iterator[Engine]:
    engine = create_engine(empty_database_url)
    metadata.create_all(engine)
    guest = {"is_open": False, "messages_per_device": 1, "messages_per_ip": 10, "daily_cap": 200}
    with engine.begin() as connection:
        connection.execute(insert(signup_settings).values(START))
        connection.execute(insert(trial_settings).values(guest))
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


def test_yonetici_kurali_okur_ve_degistirir(client: TestClient, engine: Engine) -> None:
    assert client.get(PATH).json() == START

    response = client.put(PATH, json=CODIT)

    assert (response.status_code, response.json()) == (200, CODIT)
    assert client.get(PATH).json() == CODIT
    (log,) = _logs(engine)
    assert (log.action, log.actor_user_id) == ("signup_settings.updated", ADMIN)
    assert (log.before, log.after) == (START, CODIT)
    contract = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    root = {"$ref": "#/components/schemas/SignupSettings", "components": contract["components"]}
    Draft202012Validator(root).validate(response.json())


def test_alan_adlari_duzeltilir_ve_ayni_kural_yeniden_yazilmaz(
    client: TestClient, engine: Engine
) -> None:
    typed = {"open_to": "domains", "domains": [" Codit.com", "bücher.de", "codit.com"]}
    expected = {"open_to": "domains", "domains": ["codit.com", "xn--bcher-kva.de"]}

    assert client.put(PATH, json=typed).json() == expected
    assert client.put(PATH, json=expected).json() == expected
    assert len(_logs(engine)) == 1


def test_herkese_acilinca_liste_saklanir(client: TestClient) -> None:
    client.put(PATH, json=CODIT)
    opened = CODIT | {"open_to": "everyone"}

    assert client.put(PATH, json=opened).json() == opened


def test_site_kurali_girissiz_okur(app: FastAPI, client: TestClient) -> None:
    client.put(PATH, json=CODIT)
    app.dependency_overrides.clear()

    body = client.get("/v1/signup-options").json()

    assert (body["signup_open_to"], body["signup_domains"]) == ("domains", ["codit.com"])


@pytest.mark.parametrize(
    "body",
    [
        {"open_to": "domains", "domains": []},
        {"open_to": "domains", "domains": ["codit"]},
        {"open_to": "domains", "domains": ["@codit.com"]},
        {"open_to": "domains", "domains": ["*.codit.com"]},
        {"open_to": "domains", "domains": [f"a{n}.com" for n in range(21)]},
        {"open_to": "nobody", "domains": ["codit.com"]},
    ],
)
def test_bos_ya_da_bozuk_liste_422_alir(
    client: TestClient, engine: Engine, body: dict[str, Any]
) -> None:
    assert client.put(PATH, json=body).status_code == 422
    assert client.get(PATH).json() == START
    assert _logs(engine) == []


@pytest.mark.parametrize("roles", [(), ("moderator",)])
def test_yonetici_olmayan_goremez_ve_degistiremez(
    app: FastAPI, client: TestClient, engine: Engine, roles: tuple[str, ...]
) -> None:
    _sign_in(app, *roles)

    assert client.get(PATH).status_code == 403
    assert client.put(PATH, json=CODIT).status_code == 403
    assert _logs(engine) == []


@pytest.mark.parametrize(
    ("email", "allowed"),
    [
        ("ayse@codit.com", True),
        ("AYSE@CODIT.COM", True),
        ("ayse@ekip.codit.com", False),
        ("ayse@xcodit.com", False),
        ("ayse@codit.com.baska.net", False),
        ("ayse@codit.com@baska.net", False),
        ("codit.com", False),
        ("ayse@", False),
        # Tam genişlikte c harfi c'ye çevrilebilirdi.
        ("ayse@\uff43odit.com", False),
    ],
)
def test_alan_adi_tam_eslesir(email: str, allowed: bool) -> None:
    assert SignupRule(OpenTo.DOMAINS, ("codit.com",)).allows(email) is allowed


def test_baska_harfe_donusen_alan_adi_kabul_edilmez() -> None:
    assert normalize_domain("straße.de") is None
    assert normalize_domain("bücher.de") == "xn--bcher-kva.de"
