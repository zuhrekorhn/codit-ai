"""Hesap silme: DELETE /v1/me ve Keycloak'taki girişi kapatan arka plan işi.

Gerçek uygulama ve PostgreSQL ile. Giriş yapan kişi ve Keycloak taklit edilir.
"""

import asyncio
import json
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
from codit_platform.auth import Identity, User, current_identity, current_user
from codit_platform.db import create_engine as create_async_engine
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, Row, Table, create_engine, func, insert, select, update

from account_service.adapters.admin_lock import SqlAdminLock
from account_service.adapters.deletions import SqlAccountDeletions
from account_service.adapters.keycloak import open_identity_provider
from account_service.adapters.profiles import SqlProfileRepository
from account_service.adapters.tables import metadata, outbox, signup_settings, users
from account_service.adapters.user_directory import KeycloakUserDirectory
from account_service.adapters.user_list import SqlUserList
from account_service.application.current_admins import CurrentAdmins
from account_service.application.delete_account import CloseIdentities, DeleteAccount
from account_service.config import AccountApiSettings
from account_service.main import create_app


class Keycloak:
    """Tek kullanıcısı olan sahte Keycloak. down ise cevap vermez, user None ise kayıt yoktur."""

    def __init__(self) -> None:
        self.down = False
        self.user: dict[str, Any] | None = {
            "email": "ayse@codit.test",
            "enabled": True,
            "attributes": {"locale": ["tr"]},
        }
        self.sessions = 2
        self.admin_calls = 0
        # admin rolü olanlar ve giriş yapıp yapamadıkları.
        self.admins: dict[str, bool] = {}
        self.fails: str | None = None

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/token"):
            return httpx2.Response(200, json={"access_token": "t-1", "expires_in": 300})
        self.admin_calls += 1
        path = request.url.path
        if self.down or (self.fails is not None and path.endswith(self.fails)):
            return httpx2.Response(500)
        if path.endswith("/roles/admin/users"):
            found = [{"id": subject, "enabled": on} for subject, on in self.admins.items()]
            return httpx2.Response(200, json=found)
        if self.user is None:
            return httpx2.Response(404)
        if path.endswith("/role-mappings/realm"):
            return self._roles(path.split("/")[-3], request)
        if path.endswith("/logout"):
            # Hesap açıkken oturumlar kapansaydı kişi araya yeni bir oturum sokabilirdi.
            assert self.user["enabled"] is False
            self.sessions = 0
        elif request.method == "GET":
            return httpx2.Response(200, json=self.user)
        else:
            self.user |= json.loads(request.content)
        return httpx2.Response(204)

    def _roles(self, subject: str, request: httpx2.Request) -> httpx2.Response:
        if request.method == "GET":
            names = ["user", "admin"] if subject in self.admins else ["user"]
            return httpx2.Response(200, json=[{"id": f"r-{name}", "name": name} for name in names])
        assert json.loads(request.content) == [{"id": "r-admin", "name": "admin"}]
        del self.admins[subject]
        return httpx2.Response(204)

    @property
    def closed(self) -> bool:
        return self.user is not None and not self.user["enabled"] and self.sessions == 0


class Caller:
    """İsteği yapan kişi. Parolasını signed_in kadar önce girdi, None ise token söylemiyor."""

    def __init__(self) -> None:
        self.signed_in: timedelta | None = timedelta(minutes=1)
        self.subject = "kc-1"

    def identity(self) -> Identity:
        since = self.signed_in
        signed_in_at = None if since is None else datetime.now(UTC) - since
        return Identity(self.subject, "Ayşe Yılmaz", authenticated_at=signed_in_at)


@pytest.fixture
def keycloak() -> Keycloak:
    return Keycloak()


@pytest.fixture
def caller() -> Caller:
    return Caller()


@pytest.fixture
def database(empty_database_url: str) -> Iterator[Engine]:
    engine = create_engine(empty_database_url)
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(insert(signup_settings).values(open_to="everyone", domains=[]))
    yield engine
    engine.dispose()


@pytest.fixture
def app(
    settings: AccountApiSettings, empty_database_url: str, keycloak: Keycloak, caller: Caller
) -> FastAPI:
    app = create_app(
        settings.model_copy(update={"database_url": SecretStr(empty_database_url)}),
        keycloak_transport=httpx2.MockTransport(keycloak),
    )
    app.dependency_overrides[current_identity] = caller.identity
    app.dependency_overrides[current_user] = lambda: User(uuid.uuid4(), frozenset(), frozenset())
    return app


@pytest.fixture
def client(app: FastAPI, database: Engine) -> Iterator[TestClient]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    options = {"loop_factory": asyncio.SelectorEventLoop}
    with TestClient(app, backend_options=options) as client:
        yield client


def _rows(database: Engine, table: Table) -> list[Row[Any]]:
    with database.connect() as connection:
        return list(connection.execute(select(table).order_by(table.c.created_at)))


def _deleted_events(database: Engine) -> list[dict[str, Any]]:
    return [row.payload for row in _rows(database, outbox) if row.event_type == "user.deleted"]


def _close_identities(database_url: str, keycloak: Keycloak) -> None:
    """account-worker'ın bir turu."""

    async def turn() -> None:
        engine = create_async_engine(database_url)
        transport = httpx2.MockTransport(keycloak)
        async with open_identity_provider("http://keycloak", "gizli", transport) as identities:
            await CloseIdentities(SqlAccountDeletions(engine), identities)()
        await engine.dispose()

    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(turn())


def test_hesap_silinir_haber_verilir_ve_giris_kapanir(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    me = client.post("/v1/me").json()

    response = client.delete("/v1/me")

    assert (response.status_code, response.content) == (202, b"")
    (user,) = _rows(database, users)
    assert user.deleted_at is not None
    assert _deleted_events(database) == [
        {"user_id": me["user"]["id"], "workspace_ids": [me["workspaces"][0]["id"]]}
    ]
    assert keycloak.closed
    assert user.identity_closed_at is not None
    assert client.get("/v1/me").json()["code"] == "account_deleted"


@pytest.mark.parametrize("signed_in", [timedelta(minutes=5, seconds=5), None])
def test_parolasini_yeni_girmemis_kisiden_yeniden_giris_istenir(
    client: TestClient,
    database: Engine,
    keycloak: Keycloak,
    caller: Caller,
    signed_in: timedelta | None,
) -> None:
    client.post("/v1/me")
    caller.signed_in = signed_in

    response = client.delete("/v1/me")

    assert (response.status_code, response.json()["code"]) == (401, "reauth_required")
    assert _rows(database, users)[0].deleted_at is None
    assert _deleted_events(database) == []
    assert not keycloak.closed


def test_tekrar_gelen_istek_ikinci_olay_uretmez(
    client: TestClient, database: Engine, caller: Caller
) -> None:
    client.post("/v1/me")
    client.delete("/v1/me")
    before = _rows(database, users)
    # Hesap zaten silinmiş. Girişi kapalı kişiden yeniden giriş istenmez.
    caller.signed_in = timedelta(hours=1)

    assert client.delete("/v1/me").status_code == 202

    assert _rows(database, users) == before
    assert len(_deleted_events(database)) == 1


def test_ayni_anda_gelen_iki_silme_tek_olay_yazar(
    client: TestClient, database: Engine, empty_database_url: str
) -> None:
    user_id = uuid.UUID(client.post("/v1/me").json()["user"]["id"])

    async def delete_twice() -> None:
        engine = create_async_engine(empty_database_url)
        deletions = SqlAccountDeletions(engine)
        await asyncio.gather(deletions.delete(user_id), deletions.delete(user_id))
        await engine.dispose()

    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(delete_twice())

    assert len(_deleted_events(database)) == 1


def test_onay_vermemis_kullanici_da_hesabini_silebilir(client: TestClient) -> None:
    assert client.post("/v1/me").json()["consents_required"] != []

    assert client.delete("/v1/me").status_code == 202


def test_profili_olmayan_kisi_silemez(client: TestClient) -> None:
    response = client.delete("/v1/me")

    assert (response.status_code, response.json()["code"]) == (401, "profile_required")


def test_keycloak_cevap_vermezse_hesap_yine_silinir_girisi_worker_kapatir(
    client: TestClient, database: Engine, empty_database_url: str, keycloak: Keycloak
) -> None:
    client.post("/v1/me")
    keycloak.down = True
    assert client.delete("/v1/me").status_code == 202
    assert len(_deleted_events(database)) == 1

    _close_identities(empty_database_url, keycloak)
    assert _rows(database, users)[0].identity_closed_at is None

    keycloak.down = False
    _close_identities(empty_database_url, keycloak)
    assert keycloak.closed
    assert _rows(database, users)[0].identity_closed_at is not None


def test_worker_acik_ve_kapanmis_hesaplara_dokunmaz(
    client: TestClient, empty_database_url: str, keycloak: Keycloak
) -> None:
    client.post("/v1/me")
    calls = keycloak.admin_calls
    _close_identities(empty_database_url, keycloak)
    assert keycloak.admin_calls == calls

    client.delete("/v1/me")
    calls = keycloak.admin_calls
    _close_identities(empty_database_url, keycloak)
    assert keycloak.admin_calls == calls


def test_keycloakta_kaydi_kalmamis_hesap_kapanmis_sayilir(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    client.post("/v1/me")
    keycloak.user = None

    assert client.delete("/v1/me").status_code == 202

    assert _rows(database, users)[0].identity_closed_at is not None


def test_son_yonetici_hesabini_silemez(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    client.post("/v1/me")
    # Girişi kapalı bir yönetici paneli açamaz, geride kalan sayılmaz.
    keycloak.admins = {"kc-1": True, "kc-kapali": False}

    response = client.delete("/v1/me")

    assert (response.status_code, response.json()["code"]) == (409, "last_admin")
    assert _rows(database, users)[0].deleted_at is None
    assert not keycloak.closed
    assert "kc-1" in keycloak.admins


@pytest.mark.parametrize("column", ["deleted_at", "blocked_at"])
def test_silinmis_ya_da_engelli_yonetici_geride_kalan_sayilmaz(
    client: TestClient, database: Engine, keycloak: Keycloak, caller: Caller, column: str
) -> None:
    caller.subject = "kc-2"
    client.post("/v1/me")
    # Keycloak'a henüz işlenmediği için orada hâlâ açık görünüyor.
    with database.begin() as connection:
        connection.execute(update(users).values({column: func.now()}))
    caller.subject = "kc-1"
    client.post("/v1/me")
    keycloak.admins = {"kc-1": True, "kc-2": True}

    assert client.delete("/v1/me").json()["code"] == "last_admin"


def test_hesabini_silen_yoneticinin_rolu_alinir(client: TestClient, keycloak: Keycloak) -> None:
    client.post("/v1/me")
    # Öteki yönetici siteye hiç girmemiş olabilir.
    keycloak.admins = {"kc-1": True, "kc-2": True}

    assert client.delete("/v1/me").status_code == 202

    assert keycloak.closed
    assert keycloak.admins == {"kc-2": True}


def test_alinamayan_rolu_worker_alir(
    client: TestClient, database: Engine, empty_database_url: str, keycloak: Keycloak
) -> None:
    client.post("/v1/me")
    keycloak.admins = {"kc-1": True, "kc-2": True}
    keycloak.fails = "/role-mappings/realm"
    assert client.delete("/v1/me").status_code == 202
    assert _rows(database, users)[0].identity_closed_at is None

    keycloak.fails = None
    _close_identities(empty_database_url, keycloak)

    assert keycloak.admins == {"kc-2": True}
    assert _rows(database, users)[0].identity_closed_at is not None


def test_iki_yonetici_ayni_anda_hesabini_silerse_biri_kalir(
    client: TestClient,
    database: Engine,
    empty_database_url: str,
    keycloak: Keycloak,
    caller: Caller,
) -> None:
    subjects = ["kc-1", "kc-2"]
    for subject in subjects:
        caller.subject = subject
        client.post("/v1/me")
    results: list[bool | BaseException] = []

    async def delete_both() -> None:
        engine = create_async_engine(empty_database_url)
        transport = httpx2.MockTransport(keycloak)
        directory = KeycloakUserDirectory("http://keycloak", "gizli", transport)
        # Roller Keycloak'ta duruyor, kararı yalnızca kilit ve veritabanı ayırabilir.
        keycloak.admins = dict.fromkeys(subjects, True)
        async with open_identity_provider("http://keycloak", "gizli", transport) as identities:
            deletions = SqlAccountDeletions(engine)
            delete = DeleteAccount(
                SqlProfileRepository(engine),
                deletions,
                CloseIdentities(deletions, identities),
                CurrentAdmins(directory, SqlUserList(engine)),
                SqlAdminLock(engine),
            )
            now = datetime.now(UTC)
            results.extend(
                await asyncio.gather(
                    *(delete(sub, now) for sub in subjects), return_exceptions=True
                )
            )
        await directory.aclose()
        await engine.dispose()

    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(delete_both())

    assert sorted(type(result).__name__ for result in results) == ["LastAdminError", "bool"]
    assert len(_deleted_events(database)) == 1
