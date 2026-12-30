"""Yetki kaldırma: DELETE /v1/admin/account/admins/{id}.

Gerçek uygulama ve PostgreSQL ile. İsteği yapan yönetici ve Keycloak taklit edilir.
"""

import asyncio
import json
import uuid
from collections.abc import Iterator
from typing import Any

import httpx2
import pytest
from codit_platform.auth import User, current_user
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, func, insert, select, update

from account_service.adapters.admin_lock import ADMIN_LOCK
from account_service.adapters.tables import audit_logs, metadata, users, workspaces
from account_service.config import AccountApiSettings
from account_service.main import create_app

AYSE = uuid.uuid4()
DENIZ = uuid.uuid4()
UYE = uuid.uuid4()
SUBJECTS = {AYSE: "kc-ayse", DENIZ: "kc-deniz", UYE: "kc-uye"}


class Keycloak:
    """Sahte Keycloak: kimin yönetici olduğu ve kimin oturumunun kapandığı."""

    def __init__(self, database: Engine) -> None:
        self._database = database
        self.admins = {"kc-ayse", "kc-deniz"}
        self.logged_out: list[str] = []
        # Düşen istekler, ör. "DELETE realm".
        self.fails: set[str] = set()
        # Rol silinir ama cevabı yolda kaybolur.
        self.loses_answer = False
        self.actions_at_removal: list[str] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        path = request.url.path
        if path.endswith("/token"):
            return httpx2.Response(200, json={"access_token": "t-1", "expires_in": 300})
        if f"{request.method} {path.rsplit('/', 1)[-1]}" in self.fails:
            return httpx2.Response(500)
        if path.endswith("/roles/admin/users"):
            found = [{"id": subject, "enabled": True} for subject in sorted(self.admins)]
            return httpx2.Response(200, json=found)
        subject = path.split("/users/")[1].split("/")[0]
        if path.endswith("/logout"):
            self.logged_out.append(subject)
            return httpx2.Response(204)
        return self._roles(subject, request)

    def _roles(self, subject: str, request: httpx2.Request) -> httpx2.Response:
        if request.method == "GET":
            names = ["user", "admin"] if subject in self.admins else ["user"]
            return httpx2.Response(200, json=[{"id": f"r-{name}", "name": name} for name in names])
        assert json.loads(request.content) == [{"id": "r-admin", "name": "admin"}]
        self.actions_at_removal = _actions(self._database)
        self.admins.discard(subject)
        return httpx2.Response(500 if self.loses_answer else 204)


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
def keycloak(database: Engine) -> Keycloak:
    return Keycloak(database)


@pytest.fixture
def app(settings: AccountApiSettings, empty_database_url: str, keycloak: Keycloak) -> FastAPI:
    app = create_app(
        settings.model_copy(update={"database_url": SecretStr(empty_database_url)}),
        keycloak_transport=httpx2.MockTransport(keycloak),
    )
    _sign_in(app, AYSE)
    return app


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    options = {"loop_factory": asyncio.SelectorEventLoop}
    with TestClient(app, backend_options=options) as client:
        yield client


def _sign_in(app: FastAPI, user_id: uuid.UUID, *roles: str) -> None:
    app.dependency_overrides[current_user] = lambda: User(
        user_id, frozenset(), frozenset(roles or ("user", "admin")), second_factor=True
    )


def _remove(client: TestClient, user_id: uuid.UUID = DENIZ) -> tuple[int, str | None]:
    response = client.delete(f"/v1/admin/account/admins/{user_id}")
    return response.status_code, response.json()["code"] if response.content else None


def _actions(database: Engine) -> list[str]:
    with database.connect() as connection:
        return list(connection.scalars(select(audit_logs.c.action).order_by(audit_logs.c.id)))


def test_yetki_kalkar_ve_oturumlar_kapanir(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    assert _remove(client) == (204, None)

    assert keycloak.admins == {"kc-ayse"}
    assert keycloak.logged_out == ["kc-deniz"]
    with database.connect() as connection:
        blocked = select(users.c.blocked_at).where(users.c.id == DENIZ)
        assert connection.scalar(blocked) is None


def test_islem_gecmisine_keycloaka_yazmadan_once_kaydedilir(
    client: TestClient, keycloak: Keycloak
) -> None:
    _remove(client)

    assert keycloak.actions_at_removal == ["user.admin_removed"]
    logs: list[dict[str, Any]] = client.get(
        "/v1/admin/account/audit-logs", params={"topic": "admins"}
    ).json()["items"]
    assert [(log["action"], log["actor_user_id"], log["target_id"]) for log in logs] == [
        ("user.admin_removed", str(AYSE), str(DENIZ))
    ]


def test_kimse_kendi_yetkisini_kaldiramaz(client: TestClient, keycloak: Keycloak) -> None:
    assert _remove(client, AYSE) == (409, "cannot_remove_self")
    assert "kc-ayse" in keycloak.admins


def test_yetkisi_kalkmis_ya_da_engelli_kisi_elindeki_tokenla_kaldiramaz(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    keycloak.admins = {"kc-deniz"}
    assert _remove(client) == (403, "forbidden")

    keycloak.admins = {"kc-ayse", "kc-deniz"}
    with database.begin() as connection:
        connection.execute(update(users).where(users.c.id == AYSE).values(blocked_at=func.now()))
    assert _remove(client) == (403, "forbidden")

    assert "kc-deniz" in keycloak.admins
    assert _actions(database) == []


def test_iki_yonetici_birbirini_kaldirirsa_biri_kalir(
    client: TestClient, app: FastAPI, keycloak: Keycloak
) -> None:
    assert _remove(client, DENIZ) == (204, None)

    _sign_in(app, DENIZ)
    assert _remove(client, AYSE) == (403, "forbidden")

    assert keycloak.admins == {"kc-ayse"}


def test_baska_bir_yonetici_islemi_surerken_beklemez_reddedilir(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    with database.begin() as other:
        other.execute(select(func.pg_advisory_xact_lock(ADMIN_LOCK)))
        assert _remove(client) == (409, "admin_change_in_progress")
    assert "kc-deniz" in keycloak.admins

    # Kilit açılınca aynı istek geçer.
    assert _remove(client) == (204, None)


def test_yonetici_olmayan_uyede_yetki_degismez_kayit_yazilmaz(
    client: TestClient, database: Engine
) -> None:
    assert _remove(client, UYE) == (204, None)
    assert _actions(database) == []


def test_olmayan_uye_bulunamaz(client: TestClient) -> None:
    assert _remove(client, uuid.uuid4()) == (404, "not_found")


def test_kimin_yonetici_oldugu_okunamazsa_hicbir_sey_yapilmaz(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    keycloak.fails = {"GET users"}

    assert _remove(client) == (503, "service_unavailable")

    assert _actions(database) == []
    assert "kc-deniz" in keycloak.admins


def _failures(database: Engine) -> list[Any]:
    with database.connect() as connection:
        failed = audit_logs.c.action == "user.admin_change_failed"
        return list(connection.scalars(select(audit_logs.c.after).where(failed)))


def test_yetki_alinamazsa_yapilmadigi_gecmise_yazilir(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    keycloak.fails = {"DELETE realm"}

    assert _remove(client) == (503, "service_unavailable")

    assert _actions(database) == ["user.admin_removed", "user.admin_change_failed"]
    assert _failures(database) == [{"change": "user.admin_removed", "outcome": "not_changed"}]
    assert keycloak.logged_out == []


def test_sonuc_okunamazsa_bilinmedigi_gecmise_yazilir(
    client: TestClient, database: Engine, keycloak: Keycloak, monkeypatch: pytest.MonkeyPatch
) -> None:
    roles = keycloak._roles

    def go_down(subject: str, request: httpx2.Request) -> httpx2.Response:
        keycloak.fails = {"GET users"}
        return httpx2.Response(500) if request.method == "DELETE" else roles(subject, request)

    monkeypatch.setattr(keycloak, "_roles", go_down)

    assert _remove(client) == (503, "service_unavailable")

    assert _failures(database) == [{"change": "user.admin_removed", "outcome": "unknown"}]


def test_cevabi_kaybolan_kaldirma_tamamlanmis_sayilir(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    keycloak.loses_answer = True

    assert _remove(client) == (204, None)

    assert keycloak.logged_out == ["kc-deniz"]
    assert _actions(database) == ["user.admin_removed"]


def test_oturumlar_kapanamazsa_istek_yeniden_gonderilince_kapanir(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    keycloak.fails = {"POST logout"}
    assert _remove(client) == (503, "service_unavailable")
    assert keycloak.admins == {"kc-ayse"}

    keycloak.fails = set()
    assert _remove(client) == (204, None)

    assert keycloak.logged_out == ["kc-deniz"]
    assert _actions(database) == ["user.admin_removed"]


def test_yonetici_olmayan_kaldiramaz(client: TestClient, app: FastAPI) -> None:
    _sign_in(app, UYE, "user")

    assert _remove(client)[0] == 403
