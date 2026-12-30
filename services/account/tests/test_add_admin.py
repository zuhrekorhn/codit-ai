"""Yönetici ekleme ve telefon sıfırlama: POST /v1/admin/account/admins ve .../phone-reset.

Gerçek uygulama ve PostgreSQL ile. İsteği yapan yönetici ve Keycloak taklit edilir.
"""

import asyncio
import json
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
from sqlalchemy import Engine, create_engine, func, insert, select, update

from account_service.adapters.admin_lock import ADMIN_LOCK
from account_service.adapters.tables import audit_logs, metadata, users, workspaces
from account_service.config import AccountApiSettings
from account_service.main import create_app

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "openapi" / "account.yaml"
PATH = "/v1/admin/account/admins"
AYSE = uuid.uuid4()
DENIZ = uuid.uuid4()
SUBJECTS = {AYSE: "kc-ayse", DENIZ: "kc-deniz"}
EMAIL = "deniz@ornek.com"
RESET = ["password", "logout", "otp", "otp"]


class Keycloak:
    """Sahte Keycloak. steps, bir hesapta yapılan değişiklikleri sırasıyla tutar."""

    def __init__(self) -> None:
        self.admins = {"kc-ayse"}
        self.person: dict[str, Any] = {
            "id": "kc-deniz",
            "email": EMAIL,
            "enabled": True,
            "emailVerified": True,
        }
        self.credentials = {"c1": "otp", "c2": "password", "c3": "otp"}
        self.steps: list[str] = []
        # Bu adım düşer: password, logout, otp ya da role.
        self.fails: str | None = None
        # Rol verilir ama cevabı yolda kaybolur.
        self.loses_answer = False
        self.is_down = False

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if path.endswith("/token"):
            return httpx2.Response(200, json={"access_token": "t-1", "expires_in": 300})
        if self.is_down:
            return httpx2.Response(500)
        if request.method == "GET":
            return httpx2.Response(200, json=self._read(request))
        return self._change(path, request)

    def _read(self, request: httpx2.Request) -> Any:
        path, query = request.url.path, request.url.params
        if path.endswith("/roles/admin/users"):
            return [{"id": subject, "enabled": True} for subject in sorted(self.admins)]
        if path.endswith("/roles/admin"):
            return {"id": "r-admin", "name": "admin"}
        if path.endswith("/credentials"):
            return [{"id": key, "type": kind} for key, kind in self.credentials.items()]
        assert query["exact"] == "true"
        return [self.person] if query["email"] == self.person["email"] else []

    def _change(self, path: str, request: httpx2.Request) -> httpx2.Response:
        assert "/users/kc-deniz/" in path
        name = path.rsplit("/", 1)[-1]
        step = {"realm": "role"}.get(name) or self.credentials.get(name, name)
        if step == self.fails:
            return httpx2.Response(500)
        self.steps.append(step)
        if step == "role":
            assert json.loads(request.content) == [{"id": "r-admin", "name": "admin"}]
            self.admins.add("kc-deniz")
            return httpx2.Response(500 if self.loses_answer else 204)
        self.credentials.pop(name, None)
        return httpx2.Response(204)


@pytest.fixture
def keycloak() -> Keycloak:
    return Keycloak()


@pytest.fixture
def database(empty_database_url: str) -> Iterator[Engine]:
    engine = create_engine(empty_database_url)
    metadata.create_all(engine)
    with engine.begin() as connection:
        for user_id, subject in SUBJECTS.items():
            connection.execute(
                insert(users).values(id=user_id, keycloak_sub=subject, display_name=subject)
            )
            connection.execute(
                insert(workspaces).values(
                    id=uuid.uuid4(), name="Kişisel alan", kind="personal", created_by=user_id
                )
            )
    yield engine
    engine.dispose()


@pytest.fixture
def app(
    settings: AccountApiSettings, empty_database_url: str, database: Engine, keycloak: Keycloak
) -> FastAPI:
    app = create_app(
        settings.model_copy(update={"database_url": SecretStr(empty_database_url)}),
        keycloak_transport=httpx2.MockTransport(keycloak),
    )
    _sign_in(app, "user", "admin")
    return app


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    options = {"loop_factory": asyncio.SelectorEventLoop}
    with TestClient(app, backend_options=options) as client:
        yield client


def _sign_in(app: FastAPI, *roles: str) -> None:
    app.dependency_overrides[current_user] = lambda: User(
        AYSE, frozenset(), frozenset(roles), second_factor=True
    )


def _add(client: TestClient, email: str = EMAIL) -> httpx2.Response:
    return client.post(PATH, json={"email": email})


def _reset(client: TestClient, user_id: uuid.UUID = DENIZ) -> httpx2.Response:
    return client.post(f"{PATH}/{user_id}/phone-reset")


def _code(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def _logs(database: Engine) -> list[tuple[str, Any]]:
    with database.connect() as connection:
        rows = connection.execute(
            select(audit_logs.c.action, audit_logs.c.after).order_by(audit_logs.c.id)
        )
        return [(row.action, row.after) for row in rows]


def _set_user(database: Engine, **columns: Any) -> None:
    with database.begin() as connection:
        connection.execute(update(users).where(users.c.id == DENIZ).values(**columns))


# Yönetici ekleme


def test_uye_yonetici_olur_once_eski_parolasi_ve_telefonlari_silinir(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    response = _add(client)

    assert response.status_code == 201
    body = response.json()
    assert body == {
        "user_id": str(DENIZ),
        "display_name": "kc-deniz",
        "email": EMAIL,
        "has_phone": False,
        "is_blocked": False,
    }
    contract = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    schema = {
        "$ref": "#/components/schemas/AdminAccount",
        "components": contract["components"],
    }
    assert list(Draft202012Validator(schema).iter_errors(body)) == []
    # Rol en son verilir. Oturum telefondan önce kapanır.
    assert keycloak.steps == [*RESET, "role"]
    assert _logs(database) == [("user.admin_added", None)]


def test_e_postada_buyuk_harf_ve_bosluk_fark_etmez(client: TestClient) -> None:
    assert _add(client, "  Deniz@Ornek.COM ").status_code == 201


def test_zaten_yonetici_olanin_hicbir_seyi_silinmez(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    keycloak.admins.add("kc-deniz")

    response = _add(client)

    assert (response.status_code, response.json()["has_phone"]) == (200, True)
    assert keycloak.steps == []
    assert _logs(database) == []


def test_uygun_olmayan_kisi_yonetici_olamaz(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    assert _code(_add(client, "yok@ornek.com")) == (404, "not_found")
    keycloak.person["emailVerified"] = False
    assert _code(_add(client)) == (409, "email_not_verified")
    keycloak.person |= {"emailVerified": True, "enabled": False}
    assert _code(_add(client)) == (409, "user_blocked")
    keycloak.person["enabled"] = True
    _set_user(database, blocked_at=func.now())
    assert _code(_add(client)) == (409, "user_blocked")
    _set_user(database, blocked_at=None, deleted_at=func.now())
    assert _code(_add(client)) == (409, "account_deleted")

    assert keycloak.steps == []
    assert _logs(database) == []


def test_siteye_hic_girmemis_kisi_bulunamaz(client: TestClient, keycloak: Keycloak) -> None:
    keycloak.person["id"] = "kc-yeni"

    assert _code(_add(client)) == (404, "not_found")
    assert keycloak.steps == []


@pytest.mark.parametrize("step", ["password", "logout", "otp", "role"])
def test_yarida_kalan_ekleme_kisiyi_yonetici_yapmaz_yeniden_denenince_biter(
    client: TestClient, database: Engine, keycloak: Keycloak, step: str
) -> None:
    keycloak.fails = step

    assert _code(_add(client)) == (503, "service_unavailable")

    assert keycloak.admins == {"kc-ayse"}
    failed = {"change": "user.admin_added", "outcome": "not_changed"}
    assert _logs(database) == [("user.admin_added", None), ("user.admin_change_failed", failed)]
    keycloak.fails = None
    assert _add(client).status_code == 201
    assert keycloak.credentials == {}


def test_cevabi_kaybolan_ekleme_tamamlanmis_sayilir(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    keycloak.loses_answer = True

    assert _add(client).status_code == 201
    assert _logs(database) == [("user.admin_added", None)]


@pytest.mark.parametrize("email", ["", "ab", "a" * 255])
def test_gecersiz_e_posta_reddedilir(client: TestClient, email: str) -> None:
    assert _add(client, email).status_code == 422


# Telefon sıfırlama


def test_telefonu_sifirlanan_kisi_yonetici_kalir(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    keycloak.admins.add("kc-deniz")

    assert _reset(client).status_code == 204

    assert keycloak.steps == RESET
    assert keycloak.admins == {"kc-ayse", "kc-deniz"}
    assert _logs(database) == [("user.admin_phone_reset", None)]


def test_telefonu_sifirlanamayacak_kisiler(client: TestClient, keycloak: Keycloak) -> None:
    assert _code(_reset(client, AYSE)) == (409, "cannot_reset_self")
    assert _code(_reset(client, uuid.uuid4())) == (404, "not_found")
    assert _code(_reset(client)) == (409, "not_an_admin")
    assert keycloak.steps == []


@pytest.mark.parametrize(
    ("step", "outcome"),
    [("password", "not_changed"), ("otp", "not_changed"), ("logout", "unknown")],
)
def test_yarida_kalan_sifirlama_gecmise_yazilir(
    client: TestClient, database: Engine, keycloak: Keycloak, step: str, outcome: str
) -> None:
    keycloak.admins.add("kc-deniz")
    keycloak.fails = step
    if step == "logout":
        # Telefonu olmayan kişide işin nerede kaldığı telefondan anlaşılmaz.
        keycloak.credentials = {"c2": "password"}

    assert _code(_reset(client)) == (503, "service_unavailable")

    failed = {"change": "user.admin_phone_reset", "outcome": outcome}
    assert _logs(database)[-1] == ("user.admin_change_failed", failed)
    keycloak.fails = None
    assert _reset(client).status_code == 204


# İkisinde de geçerli kurallar


def test_yetkisi_kalkmis_kisi_elindeki_tokenla_islem_yapamaz(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    keycloak.admins = {"kc-deniz"}

    assert [_code(_add(client)), _code(_reset(client))] == [(403, "forbidden")] * 2
    assert (keycloak.steps, _logs(database)) == ([], [])


def test_baska_bir_yonetici_islemi_surerken_reddedilir(
    client: TestClient, database: Engine
) -> None:
    with database.begin() as other:
        other.execute(select(func.pg_advisory_xact_lock(ADMIN_LOCK)))
        answers = [_code(_add(client)), _code(_reset(client))]
    assert answers == [(409, "admin_change_in_progress")] * 2


def test_keycloak_kapaliyken_hicbir_sey_yapilmaz(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    keycloak.is_down = True

    assert [_code(_add(client)), _code(_reset(client))] == [(503, "service_unavailable")] * 2
    assert _logs(database) == []


def test_yonetici_olmayan_islem_yapamaz(client: TestClient, app: FastAPI) -> None:
    _sign_in(app, "user")

    assert [_add(client).status_code, _reset(client).status_code] == [403, 403]
