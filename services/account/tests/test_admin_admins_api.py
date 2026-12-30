"""Yönetici listesinin ucu: gerçek uygulama ve PostgreSQL ile, Keycloak taklit edilir."""

import asyncio
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
import yaml
from codit_platform.auth import User, current_user
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, func, insert

from account_service.adapters.tables import metadata, users, workspaces
from account_service.config import AccountApiSettings
from account_service.main import create_app

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "openapi" / "account.yaml"
PATH = "/v1/admin/account/admins"
REALM = "/admin/realms/codit"


class Keycloak:
    """Sahte Keycloak: yöneticiler ve her birinin tanıttığı kimlik bilgileri."""

    def __init__(self) -> None:
        self.admins: list[dict[str, Any]] = []
        self.credentials: dict[str, list[str]] = {}
        self.failing: str | None = None
        self.status = 503
        self.hangs = False

    def add(self, subject: str, *credentials: str, **fields: Any) -> None:
        profile = {"id": subject, "email": f"{subject}@ornek.com", "enabled": True}
        self.admins.append(profile | fields)
        self.credentials[subject] = list(credentials)

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if path.endswith("/token"):
            return httpx2.Response(200, json={"access_token": "t-1", "expires_in": 300})
        if self.failing is not None and path.endswith(self.failing):
            if self.hangs:
                await asyncio.sleep(60)
            return httpx2.Response(self.status, json={})
        if path == f"{REALM}/roles/admin/users":
            # Keycloak sınır verilmezse yalnızca ilk 100 kişiyi döner.
            limit = int(request.url.params.get("max", "100"))
            return httpx2.Response(200, json=self.admins[:limit])
        subject = path.removeprefix(f"{REALM}/users/").removesuffix("/credentials")
        found = [{"id": f"c-{kind}", "type": kind} for kind in self.credentials[subject]]
        return httpx2.Response(200, json=found)


@pytest.fixture
def keycloak() -> Keycloak:
    return Keycloak()


@pytest.fixture
def engine(empty_database_url: str) -> Iterator[Engine]:
    engine = create_engine(empty_database_url)
    metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def app(
    settings: AccountApiSettings, engine: Engine, empty_database_url: str, keycloak: Keycloak
) -> FastAPI:
    app = create_app(
        settings.model_copy(update={"database_url": SecretStr(empty_database_url)}),
        keycloak_transport=httpx2.MockTransport(keycloak),
    )
    _sign_in(app, "admin")
    return app


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    options = {"loop_factory": asyncio.SelectorEventLoop}
    with TestClient(app, backend_options=options) as client:
        yield client


def _sign_in(app: FastAPI, *roles: str) -> None:
    app.dependency_overrides[current_user] = lambda: User(
        uuid.uuid4(), frozenset(), frozenset(roles), second_factor=True
    )


def _add_profile(engine: Engine, subject: str, name: str, **columns: Any) -> str:
    user_id = uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            insert(users).values(id=user_id, keycloak_sub=subject, display_name=name, **columns)
        )
        connection.execute(
            insert(workspaces).values(
                id=uuid.uuid4(), name="Kişisel alan", kind="personal", created_by=user_id
            )
        )
    return str(user_id)


def _list(client: TestClient) -> list[dict[str, Any]]:
    response = client.get(PATH)
    assert response.status_code == 200, response.text
    body = response.json()
    contract = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    root = {
        "$ref": "#/components/schemas/AdminAccountList",
        "components": contract["components"],
    }
    checker = Draft202012Validator.FORMAT_CHECKER
    assert list(Draft202012Validator(root, format_checker=checker).iter_errors(body)) == []
    items: list[dict[str, Any]] = body["items"]
    return items


def test_yoneticinin_adi_epostasi_ve_telefonu_gelir(
    client: TestClient, engine: Engine, keycloak: Keycloak
) -> None:
    ayse = _add_profile(engine, "kc-ayse", "Ayşe")
    _add_profile(engine, "kc-uye", "Sıradan üye")
    keycloak.add("kc-ayse", "password", "otp")

    assert _list(client) == [
        {
            "user_id": ayse,
            "display_name": "Ayşe",
            "email": "kc-ayse@ornek.com",
            "has_phone": True,
            "is_blocked": False,
        }
    ]


def test_telefonunu_tanitmamis_yonetici_belli_olur(
    client: TestClient, engine: Engine, keycloak: Keycloak
) -> None:
    _add_profile(engine, "kc-ayse", "Ayşe")
    keycloak.add("kc-ayse", "password")

    assert [admin["has_phone"] for admin in _list(client)] == [False]


def test_engel_keycloaka_islenmemisse_de_engelli_gorunur(
    client: TestClient, engine: Engine, keycloak: Keycloak
) -> None:
    _add_profile(engine, "kc-1", "Bizde engelli", blocked_at=func.now(), is_block_pending=True)
    _add_profile(engine, "kc-2", "Keycloak'ta kapalı")
    keycloak.add("kc-1", "otp")
    keycloak.add("kc-2", "otp", enabled=False)

    assert [admin["is_blocked"] for admin in _list(client)] == [True, True]


def test_siteye_hic_girmemis_yonetici_de_listededir(client: TestClient, keycloak: Keycloak) -> None:
    keycloak.add("kc-1", "otp", firstName="Deniz", lastName="Kaya")
    keycloak.add("kc-2", "otp", email=None)

    found = [(admin["user_id"], admin["display_name"]) for admin in _list(client)]

    assert found == [(None, "Adı yok"), (None, "Deniz Kaya")]


def test_hesabini_silen_yonetici_listede_yoktur(
    client: TestClient, engine: Engine, keycloak: Keycloak
) -> None:
    _add_profile(engine, "kc-1", "Silinen", deleted_at=func.now())
    keycloak.add("kc-1", "otp", enabled=False)

    assert _list(client) == []


def test_liste_ada_gore_siralidir_ve_yuzden_fazlasi_da_gelir(
    client: TestClient, engine: Engine, keycloak: Keycloak
) -> None:
    for subject, name in (
        ("kc-a", "Zeynep"),
        ("kc-b", "çiğdem"),
        ("kc-c", "Işık"),
        ("kc-d", "Can"),
    ):
        _add_profile(engine, subject, name)
        keycloak.add(subject, "otp")
    assert [admin["display_name"] for admin in _list(client)] == ["Can", "çiğdem", "Işık", "Zeynep"]

    for number in range(100):
        keycloak.add(f"kc-{number}", "otp")
    assert len(_list(client)) == 104


@pytest.mark.parametrize("path", ["/roles/admin/users", "/kc-ayse/credentials"])
@pytest.mark.parametrize("failure", ["kapalı", "yetki yok", "asılı"])
def test_keycloak_cevap_vermezse_eksik_liste_yerine_503_doner(
    client: TestClient, keycloak: Keycloak, path: str, failure: str
) -> None:
    keycloak.add("kc-ayse", "otp")
    keycloak.failing = path
    keycloak.status = 403 if failure == "yetki yok" else 503
    keycloak.hangs = failure == "asılı"

    response = client.get(PATH)

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")


@pytest.mark.parametrize("roles", [(), ("moderator",)])
def test_yonetici_olmayan_listeyi_goremez(
    app: FastAPI, client: TestClient, roles: tuple[str, ...]
) -> None:
    _sign_in(app, *roles)

    assert client.get(PATH).status_code == 403
