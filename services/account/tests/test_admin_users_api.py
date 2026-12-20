"""Panelin üye uçları: gerçek uygulama ve PostgreSQL ile, yalnızca yönetici taklit edilir."""

import asyncio
import logging
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
import yaml
from codit_platform.auth import Identity, User, current_identity, current_user
from codit_platform.log import configure_logging
from fastapi import FastAPI
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, insert

from account_service.adapters.tables import metadata, users, workspaces
from account_service.config import AccountApiSettings
from account_service.main import create_app

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "openapi" / "account.yaml"
NOW = datetime(2026, 12, 20, 12, tzinfo=UTC)


@pytest.fixture
def engine(empty_database_url: str) -> Iterator[Engine]:
    engine = create_engine(empty_database_url)
    metadata.create_all(engine)
    yield engine
    engine.dispose()


class Keycloak:
    """Sahte Keycloak. Gerçeği gibi kelimenin e-postada geçtiği yere bakar."""

    def __init__(self) -> None:
        self.emails: dict[str, str] = {}
        self.status = 200
        self.hangs = False
        self.searches: list[str] = []

    async def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/token"):
            return httpx2.Response(200, json={"access_token": "t-1", "expires_in": 300})
        if not request.url.path.endswith("/users"):
            # Girişte tek kişinin kaydı okunur ve güncellenir.
            return httpx2.Response(200, json={"email": "yeni@ornek.com"})
        search = request.url.params["search"]
        self.searches.append(search)
        if self.hangs:
            await asyncio.sleep(60)
        if search.startswith("id:"):
            found = [sub for sub in search[3:].split() if sub in self.emails]
        else:
            words = [word.strip("*") for word in search.split()]
            found = [s for s, mail in self.emails.items() if all(word in mail for word in words)]
        limit = int(request.url.params["max"])
        users = [{"id": sub, "email": self.emails[sub]} for sub in found[:limit]]
        return httpx2.Response(self.status, json=users)


@pytest.fixture
def keycloak() -> Keycloak:
    return Keycloak()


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


@pytest.fixture
def restored_logging() -> Iterator[None]:
    """configure_logging global ayarı değiştirir. Testten sonra eski haline döner."""
    root = logging.getLogger()
    saved = root.handlers[:], root.level
    yield
    root.handlers = saved[0]
    root.setLevel(saved[1])


def _sign_in(app: FastAPI, *roles: str) -> None:
    app.dependency_overrides[current_user] = lambda: User(
        uuid.uuid4(), frozenset(), frozenset(roles)
    )


def _add(engine: Engine, name: str, created_at: datetime = NOW, **columns: Any) -> uuid.UUID:
    user_id = uuid.uuid4()
    values = {"id": user_id, "keycloak_sub": f"kc-{user_id}", "display_name": name}
    with engine.begin() as connection:
        connection.execute(insert(users).values(values | {"created_at": created_at} | columns))
        connection.execute(
            insert(workspaces).values(
                id=uuid.uuid4(), name="Kişisel alan", kind="personal", created_by=user_id
            )
        )
    return user_id


def _search(client: TestClient, **body: Any) -> dict[str, Any]:
    response = client.post("/v1/admin/users/search", json=body)
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    _assert_matches("AdminUserList", result)
    return result


def _assert_matches(schema: str, body: Any) -> None:
    contract = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    root = {"$ref": f"#/components/schemas/{schema}", "components": contract["components"]}
    checker = Draft202012Validator.FORMAT_CHECKER
    assert list(Draft202012Validator(root, format_checker=checker).iter_errors(body)) == []


def test_en_yeni_uye_ustte_gelir(client: TestClient, engine: Engine) -> None:
    _add(engine, "Eski", NOW - timedelta(days=1))
    _add(engine, "Yeni")

    assert [user["display_name"] for user in _search(client)["items"]] == ["Yeni", "Eski"]


def test_sayfalar_hic_kimseyi_atlamaz(client: TestClient, engine: Engine) -> None:
    """Beş üye de aynı anda açılmış. Sıralarını yalnızca kimlikleri belirler."""
    added = {str(_add(engine, f"Üye {number}")) for number in range(5)}

    seen: list[str] = []
    cursor = None
    for expected in (2, 2, 1):
        page = _search(client, limit=2, cursor=cursor)
        assert len(page["items"]) == expected
        seen += [user["user_id"] for user in page["items"]]
        cursor = page["next_cursor"]

    assert cursor is None
    assert len(seen) == 5
    assert set(seen) == added


def test_son_sayfa_tam_doluysa_imlec_bostur(client: TestClient, engine: Engine) -> None:
    _add(engine, "Ayşe")

    assert _search(client, limit=1)["next_cursor"] is None


def test_silinen_hesap_listede_kimligi_silinince_yalnizca_kimligiyle_bulunur(
    client: TestClient, engine: Engine
) -> None:
    deleted = _add(engine, "Ayşe", deleted_at=NOW)
    erased = _add(engine, "Silinmiş kullanıcı", deleted_at=NOW, identity_erased_at=NOW)

    items = _search(client)["items"]
    assert [(user["user_id"], user["deleted_at"] is None) for user in items] == [
        (str(deleted), False)
    ]
    body = client.get(f"/v1/admin/users/{erased}").json()
    _assert_matches("AdminUserDetail", body)
    assert body["display_name"] == "Silinmiş kullanıcı"


def test_uyenin_kisisel_alani_gelir_ekip_alani_karismaz(client: TestClient, engine: Engine) -> None:
    user_id = _add(engine, "Ayşe")
    team = uuid.uuid4()
    with engine.begin() as connection:
        connection.execute(
            insert(workspaces).values(id=team, name="Ekip", kind="team", created_by=user_id)
        )

    items = _search(client)["items"]

    assert len(items) == 1
    assert items[0]["personal_workspace_id"] != str(team)
    detail = client.get(f"/v1/admin/users/{user_id}").json()
    assert detail == items[0] | {"email_available": True}


def _names(client: TestClient, query: str) -> list[str]:
    return [user["display_name"] for user in _search(client, query=query)["items"]]


def test_eposta_listede_ve_ayrintida_gorunur(
    client: TestClient, engine: Engine, keycloak: Keycloak
) -> None:
    ayse = _add(engine, "Ayşe")
    _add(engine, "Keycloak'ta olmayan", NOW - timedelta(days=1))
    keycloak.emails = {f"kc-{ayse}": "ayse@ornek.com"}

    assert [user["email"] for user in _search(client)["items"]] == ["ayse@ornek.com", None]
    assert len(keycloak.searches) == 1
    assert client.get(f"/v1/admin/users/{ayse}").json()["email"] == "ayse@ornek.com"


def test_arama_epostaya_da_ada_da_bakar(
    client: TestClient, engine: Engine, keycloak: Keycloak
) -> None:
    by_email = _add(engine, "Deniz")
    _add(engine, "Örnek Kişi", NOW - timedelta(days=1))
    _add(engine, "Başkası")
    keycloak.emails = {f"kc-{by_email}": "deniz@ornek.com"}

    assert _names(client, "ORNEK") == ["Deniz"]
    assert _names(client, "örnek") == ["Örnek Kişi"]
    # Aramada gelen e-posta yeniden sorulmaz.
    items = _search(client, query="deniz@ornek")["items"]
    assert items[0]["email"] == "deniz@ornek.com"
    assert keycloak.searches[-1] == "*deniz@ornek*"


@pytest.mark.parametrize("query", ["ışık", "IŞIK", "işik", "ipek ışık", '"Işık*'])
def test_turkce_harfler_ve_kelime_sirasi_aramayi_bozmaz(
    client: TestClient, engine: Engine, query: str
) -> None:
    _add(engine, "Işık İpek")
    _add(engine, "Işıl Kaya")

    assert _names(client, query) == ["Işık İpek"]


def test_ozel_isaretler_joker_sayilmaz(client: TestClient, engine: Engine) -> None:
    _add(engine, "Ayşe")
    _add(engine, "Yüzde %50")

    assert _names(client, "%5") == ["Yüzde %50"]
    assert _names(client, "__") == []


def test_kimlik_yazilinca_sahibi_bulunur(client: TestClient, engine: Engine) -> None:
    user_id = _add(engine, "Ayşe")
    _add(engine, "Başkası")
    workspace_id = client.get(f"/v1/admin/users/{user_id}").json()["personal_workspace_id"]

    assert _names(client, str(user_id)) == ["Ayşe"]
    assert _names(client, workspace_id) == ["Ayşe"]


def test_hesabini_silen_epostasiyla_bulunmaz(
    client: TestClient, engine: Engine, keycloak: Keycloak
) -> None:
    deleted = _add(engine, "Ayşe", deleted_at=NOW)
    keycloak.emails = {f"kc-{deleted}": "yilmaz@ornek.com"}

    assert _names(client, "yilmaz") == []
    assert _search(client, query="ayşe")["items"][0]["email"] is None


def test_cok_kisi_uyarsa_eksik_oldugu_soylenir(
    client: TestClient, engine: Engine, keycloak: Keycloak
) -> None:
    keycloak.emails = {f"kc-{number}": f"{number}@ornek.com" for number in range(101)}

    assert _search(client, query="ornek")["is_partial"] is True
    assert _search(client, query="77@")["is_partial"] is False


@pytest.mark.parametrize("query", ["", "  ", "a", "**", '"*a'])
def test_cok_kisa_arama_422_alir(client: TestClient, query: str) -> None:
    response = client.post("/v1/admin/users/search", json={"query": query})

    assert response.status_code == 422
    assert response.json()["errors"] == [{"field": "query", "code": "too_short"}]


@pytest.mark.usefixtures("restored_logging")
@pytest.mark.parametrize("failure", ["yetki yok", "kapalı", "asılı"])
def test_keycloak_cevap_vermezse_liste_epostasiz_gelir(
    client: TestClient,
    engine: Engine,
    keycloak: Keycloak,
    failure: str,
    capsys: pytest.CaptureFixture[str],
) -> None:
    user_id = _add(engine, "Ayşe")
    keycloak.emails = {f"kc-{user_id}": "gizli@ornek.com"}
    keycloak.status = {"yetki yok": 403, "kapalı": 503}.get(failure, 200)
    keycloak.hangs = failure == "asılı"
    configure_logging(service="account", level="DEBUG")

    for query in (None, "ayşe", "gizli@ornek.com"):
        started = time.monotonic()
        body = _search(client, query=query)
        assert time.monotonic() - started < 4
        assert body["emails_available"] is False
        assert len(body["items"]) == (0 if query == "gizli@ornek.com" else 1)
    assert client.get(f"/v1/admin/users/{user_id}").json()["email_available"] is False
    assert "gizli" not in capsys.readouterr().err


def test_panelin_hatalari_uye_girisini_durdurmaz(
    app: FastAPI, client: TestClient, keycloak: Keycloak, engine: Engine
) -> None:
    """Panelin devresi açılsa da girişin kullandığı bağlantı çalışmaya devam eder."""
    _add(engine, "Ayşe")
    keycloak.status = 503
    for _ in range(6):
        _search(client)
    assert len(keycloak.searches) == 5

    app.dependency_overrides[current_identity] = lambda: Identity("kc-yeni", "Yeni Üye")
    with_login = client.post("/v1/me")

    assert with_login.status_code == 201


def test_olmayan_uye_404_alir(client: TestClient) -> None:
    response = client.get(f"/v1/admin/users/{uuid.uuid4()}")

    assert (response.status_code, response.json()["code"]) == (404, "not_found")


def test_alanlarin_sahipleri_gelir(client: TestClient, engine: Engine, keycloak: Keycloak) -> None:
    ayse = _add(engine, "Ayşe")
    erased = _add(engine, "Silinmiş kullanıcı", deleted_at=NOW, identity_erased_at=NOW)
    ids = [
        client.get(f"/v1/admin/users/{user}").json()["personal_workspace_id"]
        for user in (ayse, erased)
    ]
    keycloak.searches.clear()

    body = client.get(
        "/v1/admin/account/workspaces", params={"id": [*ids, str(uuid.uuid4())]}
    ).json()

    _assert_matches("AdminWorkspaceList", body)
    owners = {item["id"]: item["owner"] for item in body["items"]}
    assert owners == {
        ids[0]: {"user_id": str(ayse), "display_name": "Ayşe", "is_deleted": False},
        ids[1]: {"user_id": str(erased), "display_name": "Silinmiş kullanıcı", "is_deleted": True},
    }
    assert keycloak.searches == []


def test_misafir_sinirlari_ayardan_gelir(client: TestClient, settings: AccountApiSettings) -> None:
    body = client.get("/v1/admin/account/trial-settings").json()

    _assert_matches("TrialSettings", body)
    assert body == {
        "is_open": settings.guest_chat_enabled,
        "messages_per_device": settings.trial_messages_per_device,
        "messages_per_ip": settings.trial_messages_per_ip,
        "daily_cap": settings.trial_daily_cap,
    }


def test_alan_kimligi_yazilmazsa_422_alir(client: TestClient) -> None:
    assert client.get("/v1/admin/account/workspaces").status_code == 422


@pytest.mark.parametrize("body", [{"limit": 0}, {"limit": 51}, {"cursor": "bozuk"}])
def test_gecersiz_sayfa_istegi_422_alir(client: TestClient, body: dict[str, Any]) -> None:
    response = client.post("/v1/admin/users/search", json=body)

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")


@pytest.mark.parametrize("roles", [(), ("moderator",)])
def test_yonetici_olmayan_uyeleri_goremez(
    app: FastAPI, client: TestClient, roles: tuple[str, ...]
) -> None:
    _sign_in(app, *roles)

    assert client.post("/v1/admin/users/search", json={}).status_code == 403
    assert client.get(f"/v1/admin/users/{uuid.uuid4()}").status_code == 403
    workspaces_path = f"/v1/admin/account/workspaces?id={uuid.uuid4()}"
    assert client.get(workspaces_path).status_code == 403
    assert client.get("/v1/admin/account/trial-settings").status_code == 403
