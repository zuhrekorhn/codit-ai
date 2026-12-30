"""Üyeyi engelleme: /v1/admin/users/{id}/block ve Keycloak'a işleyen arka plan işi.

Gerçek uygulama ve PostgreSQL ile. Yönetici ve Keycloak taklit edilir.
"""

import asyncio
import json
import uuid
from collections.abc import Coroutine, Iterator
from typing import Any

import httpx2
import pytest
from codit_platform.auth import User, current_user
from codit_platform.db import create_engine as create_async_engine
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, func, insert, select, update

from account_service.adapters.blocks import SqlUserBlocks
from account_service.adapters.deletions import SqlAccountDeletions
from account_service.adapters.keycloak import open_identity_provider
from account_service.adapters.tables import audit_logs, metadata, users, workspaces
from account_service.application.block_user import ApplyBlocks
from account_service.config import AccountApiSettings
from account_service.domain.block import Actor, BlockReason
from account_service.main import create_app

ADMIN = uuid.uuid4()
AYSE = uuid.uuid4()
ABUSE = {"reason": "abuse"}


class Keycloak:
    """Tek kullanıcısı olan sahte Keycloak. Adı fails'te geçen istek düşer."""

    def __init__(self) -> None:
        self.fails: set[str] = set()
        self.enabled = True
        self.sessions = 2
        self.changes = 0
        # admin rolü olanlar.
        self.admins = ["kc-Yönetici"]

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/token"):
            return httpx2.Response(200, json={"access_token": "t-1", "expires_in": 300})
        name = "logout" if request.url.path.endswith("/logout") else request.method
        if name in self.fails:
            return httpx2.Response(500)
        if request.url.path.endswith("/roles/admin/users"):
            return httpx2.Response(200, json=[{"id": sub, "enabled": True} for sub in self.admins])
        if request.url.path.endswith("/users"):
            # Panelin e-posta araması.
            return httpx2.Response(200, json=[])
        if name == "GET":
            return httpx2.Response(200, json={"email": "ayse@codit.test", "attributes": {}})
        self.changes += 1
        if name == "logout":
            self.sessions = 0
        else:
            self.enabled = json.loads(request.content)["enabled"]
        return httpx2.Response(204)


@pytest.fixture
def keycloak() -> Keycloak:
    return Keycloak()


@pytest.fixture
def database(empty_database_url: str) -> Iterator[Engine]:
    engine = create_engine(empty_database_url)
    metadata.create_all(engine)
    with engine.begin() as connection:
        for user_id, name in ((ADMIN, "Yönetici"), (AYSE, "Ayşe")):
            connection.execute(
                insert(users).values(id=user_id, keycloak_sub=f"kc-{name}", display_name=name)
            )
            connection.execute(
                insert(workspaces).values(
                    id=uuid.uuid4(), name="Kişisel alan", kind="personal", created_by=user_id
                )
            )
    yield engine
    engine.dispose()


@pytest.fixture
def app(settings: AccountApiSettings, empty_database_url: str, keycloak: Keycloak) -> FastAPI:
    app = create_app(
        settings.model_copy(update={"database_url": SecretStr(empty_database_url)}),
        keycloak_transport=httpx2.MockTransport(keycloak),
    )
    app.dependency_overrides[current_user] = lambda: User(
        ADMIN, frozenset(), frozenset({"user", "admin"}), second_factor=True
    )
    return app


@pytest.fixture
def client(app: FastAPI, database: Engine) -> Iterator[TestClient]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    options = {"loop_factory": asyncio.SelectorEventLoop}
    with TestClient(app, backend_options=options) as client:
        yield client


def _path(user_id: uuid.UUID = AYSE) -> str:
    return f"/v1/admin/users/{user_id}/block"


def _run(work: Coroutine[Any, Any, None]) -> None:
    with asyncio.Runner(loop_factory=asyncio.SelectorEventLoop) as runner:
        runner.run(work)


def _worker_turn(database_url: str, keycloak: Keycloak) -> bool:
    """Bekleyen engellerin hepsi işlendiyse True döner."""
    results = []

    async def turn() -> None:
        engine = create_async_engine(database_url)
        transport = httpx2.MockTransport(keycloak)
        async with open_identity_provider("http://keycloak", "yok", transport) as identities:
            results.append(await ApplyBlocks(SqlUserBlocks(engine), identities)())
        await engine.dispose()

    _run(turn())
    return results[0]


def _shown(client: TestClient) -> dict[str, Any]:
    body: dict[str, Any] = client.get(f"/v1/admin/users/{AYSE}").json()
    return body


def test_engellenen_uyenin_girisi_ve_oturumlari_kapanir(
    client: TestClient, keycloak: Keycloak
) -> None:
    response = client.put(_path(), json=ABUSE)

    assert response.status_code == 200
    assert response.json()["is_applied"] is True
    assert (keycloak.enabled, keycloak.sessions) == (False, 0)
    shown = _shown(client)
    assert shown["blocked_at"] == response.json()["blocked_at"] is not None
    assert shown["is_block_pending"] is False


def test_engel_kalkinca_giris_yeniden_acilir(client: TestClient, keycloak: Keycloak) -> None:
    client.put(_path(), json=ABUSE)

    response = client.delete(_path())

    assert response.json() == {"blocked_at": None, "is_applied": True}
    assert keycloak.enabled is True


def test_tekrarlanan_istek_bir_sey_degistirmez(client: TestClient, keycloak: Keycloak) -> None:
    # Engelsiz üyede Keycloak'a hiç gidilmez, yoksa yanlış paroladan kilitlenen hesap açılırdı.
    assert client.delete(_path()).status_code == 200
    assert keycloak.changes == 0
    first = client.put(_path(), json=ABUSE).json()
    changes = keycloak.changes

    assert client.put(_path(), json={"reason": "other"}).json() == first
    assert keycloak.changes == changes
    logs = client.get("/v1/admin/account/audit-logs").json()["items"]
    assert len(logs) == 1


def test_islemler_denetim_kaydina_yazilir(client: TestClient) -> None:
    client.put(_path(), json=ABUSE)
    client.delete(_path())

    logs = client.get("/v1/admin/account/audit-logs", params={"topic": "users"}).json()["items"]

    assert [(log["action"], log["after"]) for log in logs] == [
        ("user.unblocked", None),
        ("user.blocked", {"reason": "abuse"}),
    ]
    assert {log["actor_user_id"] for log in logs} == {str(ADMIN)}
    assert {(log["target_type"], log["target_id"]) for log in logs} == {("user", str(AYSE))}


@pytest.mark.parametrize("failing", ["GET", "PUT", "logout"])
def test_keycloak_dusukse_engeli_worker_tamamlar(
    client: TestClient, keycloak: Keycloak, empty_database_url: str, failing: str
) -> None:
    keycloak.fails = {failing}

    response = client.put(_path(), json=ABUSE)

    assert response.status_code == 200
    assert response.json()["is_applied"] is False
    assert _shown(client)["is_block_pending"] is True
    # Başarısız tur, worker'ın "son başarılı tur" ölçümünü yenilemesin.
    assert _worker_turn(empty_database_url, keycloak) is False
    assert _shown(client)["is_block_pending"] is True

    keycloak.fails = set()
    assert _worker_turn(empty_database_url, keycloak) is True
    assert (keycloak.enabled, keycloak.sessions) == (False, 0)
    assert _shown(client)["is_block_pending"] is False


def test_yarim_kalan_engel_kaldirilinca_uye_disarida_kalmaz(
    client: TestClient, keycloak: Keycloak, empty_database_url: str
) -> None:
    # Giriş kapandı ama oturumlar kapanamadı. Kaldırma sırasında Keycloak hiç cevap vermiyor.
    keycloak.fails = {"logout"}
    client.put(_path(), json=ABUSE)
    assert keycloak.enabled is False
    keycloak.fails = {"GET"}
    assert client.delete(_path()).json() == {"blocked_at": None, "is_applied": False}

    keycloak.fails = set()
    _worker_turn(empty_database_url, keycloak)

    # Hesap çalındı diye engellendiyse eski oturumlar engel kalkınca geri gelmemeli.
    assert (keycloak.enabled, keycloak.sessions) == (True, 0)


def test_hesap_silme_giris_sistemine_yazmayi_bekler(
    client: TestClient, database: Engine, empty_database_url: str
) -> None:
    async def delete_while_applying() -> None:
        engine = create_async_engine(empty_database_url)
        blocks, saving, finish = SqlUserBlocks(engine), asyncio.Event(), asyncio.Event()

        async def save(_: str, __: bool) -> None:
            saving.set()
            await finish.wait()

        await blocks.change(Actor(ADMIN, ["admin"]), AYSE, BlockReason.ABUSE)
        applying = asyncio.create_task(blocks.apply(AYSE, save))
        await saving.wait()
        deleting = asyncio.create_task(SqlAccountDeletions(engine).delete(AYSE))
        done, _ = await asyncio.wait({deleting}, timeout=0.5)
        finish.set()
        await asyncio.gather(applying, deleting)
        await engine.dispose()
        assert not done

    _run(delete_while_applying())


def test_iki_yonetici_birbirini_ayni_anda_engelleyemez(
    database: Engine, empty_database_url: str
) -> None:
    async def block_each_other() -> None:
        engine = create_async_engine(empty_database_url)
        blocks = SqlUserBlocks(engine)
        pairs = [(ADMIN, AYSE), (AYSE, ADMIN)] * 5
        await asyncio.gather(
            *(blocks.change(Actor(a, ["admin"]), b, BlockReason.OTHER) for a, b in pairs),
            return_exceptions=True,
        )
        await engine.dispose()

    _run(block_each_other())

    with database.connect() as connection:
        blocked = select(func.count()).where(users.c.blocked_at.is_not(None))
        assert connection.scalar(blocked) == 1


def test_beklerken_silinen_hesapta_bekleyen_engel_kalmaz(
    client: TestClient, keycloak: Keycloak, empty_database_url: str
) -> None:
    keycloak.fails = {"GET"}
    client.put(_path(), json=ABUSE)

    async def delete() -> None:
        engine = create_async_engine(empty_database_url)
        await SqlAccountDeletions(engine).delete(AYSE)
        await engine.dispose()

    _run(delete())

    assert _shown(client)["is_block_pending"] is False


def test_silinen_hesabin_girisi_yeniden_acilmaz(
    client: TestClient, database: Engine, keycloak: Keycloak, empty_database_url: str
) -> None:
    client.put(_path(), json=ABUSE)
    keycloak.fails = {"GET"}
    client.delete(_path())
    keycloak.fails = set()
    with database.begin() as connection:
        connection.execute(update(users).where(users.c.id == AYSE).values(deleted_at=func.now()))

    _worker_turn(empty_database_url, keycloak)

    assert keycloak.enabled is False
    for response in (client.put(_path(), json=ABUSE), client.delete(_path())):
        assert (response.status_code, response.json()["code"]) == (409, "account_deleted")


def test_yonetici_kendi_engelini_degistiremez(client: TestClient, database: Engine) -> None:
    for response in (client.put(_path(ADMIN), json=ABUSE), client.delete(_path(ADMIN))):
        assert (response.status_code, response.json()["code"]) == (409, "cannot_block_self")


def test_engelli_yonetici_elindeki_tokenla_islem_yapamaz(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    with database.begin() as connection:
        connection.execute(update(users).where(users.c.id == ADMIN).values(blocked_at=func.now()))

    assert client.put(_path(), json=ABUSE).status_code == 403
    assert keycloak.enabled is True
    with database.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(audit_logs)) == 0


def test_yonetici_yetkisi_kaldirilmadan_engellenemez(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    keycloak.admins.append("kc-Ayşe")

    response = client.put(_path(), json=ABUSE)

    assert (response.status_code, response.json()["code"]) == (409, "user_is_admin")
    assert _shown(client)["blocked_at"] is None
    # Engelliyken yönetici yapılmış birinin engeli kaldırılabilir.
    with database.begin() as connection:
        connection.execute(update(users).where(users.c.id == AYSE).values(blocked_at=func.now()))
    assert client.delete(_path()).json() == {"blocked_at": None, "is_applied": True}


def test_yetkisi_kalkmis_kisi_elindeki_tokenla_islem_yapamaz(
    client: TestClient, keycloak: Keycloak
) -> None:
    keycloak.admins = ["kc-baska"]

    for response in (client.put(_path(), json=ABUSE), client.delete(_path())):
        assert (response.status_code, response.json()["code"]) == (403, "forbidden")
    assert keycloak.changes == 0


def test_hesabini_silen_yonetici_engellenmek_istenirse_silindigi_soylenir(
    client: TestClient, database: Engine, keycloak: Keycloak
) -> None:
    # Keycloak o sırada cevap vermediyse rolü bir süre daha durur.
    keycloak.admins.append("kc-Ayşe")
    with database.begin() as connection:
        connection.execute(update(users).where(users.c.id == AYSE).values(deleted_at=func.now()))

    assert client.put(_path(), json=ABUSE).json()["code"] == "account_deleted"


def test_olmayan_uye_ve_bilinmeyen_neden_reddedilir(client: TestClient) -> None:
    assert client.put(_path(uuid.uuid4()), json=ABUSE).status_code == 404
    assert client.delete(_path(uuid.uuid4())).status_code == 404
    assert client.put(_path(), json={"reason": "canım istedi"}).status_code == 422


def test_yonetici_olmayan_engelleyemez(client: TestClient, app: FastAPI) -> None:
    app.dependency_overrides[current_user] = lambda: User(
        uuid.uuid4(), frozenset(), frozenset({"user"})
    )

    assert client.put(_path(), json=ABUSE).status_code == 403
    assert client.delete(_path()).status_code == 403
    assert client.get("/v1/admin/account/audit-logs").status_code == 403
