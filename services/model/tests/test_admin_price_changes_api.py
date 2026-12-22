"""/v1/admin/price-changes uçları, gerçek PostgreSQL ile."""

import dataclasses
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, insert, select, update

from model_service.adapters.tables import (
    audit_logs,
    model_prices,
    models,
    price_changes,
    price_checks,
)
from model_service.domain.managed_model import PriceAmounts
from model_service.seed import FAKE_MODEL_ID

pytestmark = pytest.mark.usefixtures("seeded")

URL = "/v1/admin/price-changes"
OLD = dataclasses.asdict(PriceAmounts(100, 200, None, None, None, None))
NEW = dataclasses.asdict(PriceAmounts(900, 1800, None, None, None, None))


@pytest.fixture
def change_id(engine: Engine) -> uuid.UUID:
    """Yöneticiye sorulan bir değişiklik."""
    return _add(engine, "asking")


def _add(engine: Engine, status: str, **values: Any) -> uuid.UUID:
    row = {"model_id": FAKE_MODEL_ID, "status": status, "old_amounts": OLD, "new_amounts": NEW}
    query = insert(price_changes).values(row | values).returning(price_changes.c.id)
    with engine.begin() as connection:
        added: uuid.UUID = connection.execute(query).scalar_one()
    return added


def _row(engine: Engine, change_id: uuid.UUID) -> Any:
    with engine.connect() as connection:
        query = select(price_changes).where(price_changes.c.id == change_id)
        return connection.execute(query).one()


def _items(client: TestClient) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = client.get(URL).json()["items"]
    return items


def _post(client: TestClient, change_id: uuid.UUID, action: str, version: object = 1) -> Any:
    return client.post(f"{URL}/{change_id}/{action}", json={"version": version})


def test_karar_bekleyen_degisiklik_iki_fiyatiyla_gelir(
    admin_client: TestClient, change_id: uuid.UUID
) -> None:
    (item,) = _items(admin_client)
    assert (item["id"], item["model_id"]) == (str(change_id), str(FAKE_MODEL_ID))
    assert (item["provider"], item["status"], item["version"]) == ("fake", "asking", 1)
    assert (item["old_amounts"], item["new_amounts"]) == (OLD, NEW)
    assert (item["second_amounts"], item["decided_at"]) == (None, None)


def test_gordum_kaydedilmis_degisikligi_listeden_cikarir(
    admin_client: TestClient, engine: Engine, admin_id: uuid.UUID
) -> None:
    applied = _add(engine, "applied", decided_at="2026-12-22T10:00:00Z")
    assert [item["status"] for item in _items(admin_client)] == ["applied"]

    assert _post(admin_client, applied, "seen").status_code == 204
    first = _row(engine, applied)
    assert _post(admin_client, applied, "seen").status_code == 204

    assert _items(admin_client) == []
    assert first.seen_by == admin_id
    assert _row(engine, applied).seen_at == first.seen_at


def test_gordum_karar_bekleyen_degisikligi_kapatmaz(
    admin_client: TestClient, engine: Engine, change_id: uuid.UUID
) -> None:
    assert _post(admin_client, change_id, "seen").status_code == 204
    assert len(_items(admin_client)) == 1
    assert _row(engine, change_id).status == "asking"


def test_onaylanan_fiyat_yoneticinin_adiyla_kaydedilir(
    admin_client: TestClient, engine: Engine, change_id: uuid.UUID, admin_id: uuid.UUID
) -> None:
    assert _post(admin_client, change_id, "apply").status_code == 204

    row = _row(engine, change_id)
    assert (row.status, row.decided_by, row.seen_by) == ("applied", admin_id, admin_id)
    assert (row.is_confirmed, row.version) == (True, 2)
    with engine.connect() as connection:
        query = select(model_prices).where(model_prices.c.id == row.new_price_id)
        price = connection.execute(query).one()
        actions = connection.execute(select(audit_logs.c.action)).scalars().all()
    assert (price.input_per_mtok, price.output_per_mtok) == (900, 1800)
    assert price.created_by == admin_id
    assert actions == ["model.price_created"]
    assert _items(admin_client) == []


def test_reddedilen_fiyat_kaydedilmez(
    admin_client: TestClient, engine: Engine, change_id: uuid.UUID, admin_id: uuid.UUID
) -> None:
    assert _post(admin_client, change_id, "reject").status_code == 204

    row = _row(engine, change_id)
    assert (row.status, row.decided_by, row.new_price_id) == ("rejected", admin_id, None)
    with engine.connect() as connection:
        (log,) = connection.execute(select(audit_logs)).all()
    assert (log.action, log.target_id, log.after) == (
        "model.price_rejected",
        str(FAKE_MODEL_ID),
        NEW,
    )
    assert _items(admin_client) == []


@pytest.mark.parametrize("action", ["seen", "apply", "reject"])
def test_ekranda_eski_surum_varsa_karar_kabul_edilmez(
    admin_client: TestClient, engine: Engine, change_id: uuid.UUID, action: str
) -> None:
    response = _post(admin_client, change_id, action, version=2)
    assert (response.status_code, response.json()["code"]) == (409, "price_change_outdated")
    row = _row(engine, change_id)
    assert (row.status, row.seen_at) == ("asking", None)


@pytest.mark.parametrize("action", ["apply", "reject"])
def test_kapanmis_degisiklige_karar_verilmez(
    admin_client: TestClient, engine: Engine, action: str
) -> None:
    closed = _add(engine, "withdrawn", decided_at="2026-12-22T10:00:00Z")
    assert _items(admin_client) == []
    assert _post(admin_client, closed, action).status_code == 409


@pytest.mark.parametrize("action", ["seen", "apply", "reject"])
def test_olmayan_degisiklik_404_surumsuz_istek_422_alir(
    admin_client: TestClient, change_id: uuid.UUID, action: str
) -> None:
    assert _post(admin_client, uuid.uuid4(), action).status_code == 404
    assert _post(admin_client, change_id, action, version="1").status_code == 422


def test_son_kontrolun_zamani_ve_listede_olmayan_modeller_doner(
    admin_client: TestClient, engine: Engine
) -> None:
    before = admin_client.get(URL).json()
    assert (before["last_checked_at"], before["unlisted_models"]) == (None, [])
    check = {"id": 1, "checked_at": "2026-12-22T10:00:00Z", "unlisted_model_ids": [FAKE_MODEL_ID]}
    with engine.begin() as connection:
        connection.execute(insert(price_checks).values(check))

    after = admin_client.get(URL).json()
    assert after["last_checked_at"] == "2026-12-22T10:00:00Z"
    assert [model["model_id"] for model in after["unlisted_models"]] == [str(FAKE_MODEL_ID)]

    with engine.begin() as connection:
        connection.execute(update(models).values(status="inactive", deactivated_at=func.now()))
    assert admin_client.get(URL).json()["unlisted_models"] == []


def test_yalnizca_admin_gorebilir(
    admin_client: TestClient, sign_in: Callable[[list[str]], None], change_id: uuid.UUID
) -> None:
    sign_in(["user"])
    assert admin_client.get(URL).status_code == 403
    assert _post(admin_client, change_id, "apply").status_code == 403
