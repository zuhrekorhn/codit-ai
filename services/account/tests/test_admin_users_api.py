"""Panelin üye uçları: gerçek uygulama ve PostgreSQL ile, yalnızca yönetici taklit edilir."""

import asyncio
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from codit_platform.auth import User, current_user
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


@pytest.fixture
def app(settings: AccountApiSettings, engine: Engine, empty_database_url: str) -> FastAPI:
    app = create_app(settings.model_copy(update={"database_url": SecretStr(empty_database_url)}))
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
    _assert_matches("AdminUser", body)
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
    assert client.get(f"/v1/admin/users/{user_id}").json() == items[0]


def test_olmayan_uye_404_alir(client: TestClient) -> None:
    response = client.get(f"/v1/admin/users/{uuid.uuid4()}")

    assert (response.status_code, response.json()["code"]) == (404, "not_found")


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
