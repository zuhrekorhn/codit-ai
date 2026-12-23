"""Kredi tablolarının kuralları: veritabanı bozuk kaydı kendisi reddediyor mu?

Kurallar services/billing/SCHEMA.md dosyasında. Testler migration'ları gerçek
PostgreSQL'e uygular, yani tables.py'yi değil canlıda çalışacak şemayı dener.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import (
    Connection,
    Executable,
    Table,
    create_engine,
    delete,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.exc import DBAPIError, IntegrityError

from billing_service.adapters.tables import (
    credit_grants,
    credit_reservations,
    credit_transactions,
    spendings,
)

PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"
WORKSPACE = uuid.uuid4()
NOON = datetime(2026, 12, 19, 12, tzinfo=UTC)
SETTLED = {
    "status": "settled",
    "actual_millicredits": 44,
    "uncovered_millicredits": 0,
    "closed_at": NOON,
}


@pytest.fixture
def connection(monkeypatch: pytest.MonkeyPatch, empty_database_url: str) -> Iterator[Connection]:
    monkeypatch.setenv("BILLING_DATABASE_URL", empty_database_url)
    command.upgrade(Config(toml_file=PYPROJECT), "head")
    engine = create_engine(empty_database_url)
    with engine.connect() as connection:
        yield connection
    engine.dispose()


def _add(connection: Connection, table: Table, values: dict[str, Any]) -> uuid.UUID:
    id_ = connection.execute(insert(table).values(values).returning(table.c.id)).scalar_one()
    assert isinstance(id_, uuid.UUID)
    return id_


def _grant(connection: Connection, **changes: Any) -> uuid.UUID:
    values = {
        "workspace_id": WORKSPACE,
        "source": "adjustment",
        "amount_millicredits": 500_000,
        "note": "Telafi",
        "granted_at": NOON,
    }
    return _add(connection, credit_grants, values | changes)


def _reservation(connection: Connection, **changes: Any) -> uuid.UUID:
    values = {
        "workspace_id": WORKSPACE,
        "source": "chat",
        "ref_id": uuid.uuid4(),
        "is_free": False,
        "estimated_millicredits": 1_000,
        "status": "open",
        "created_at": NOON,
        "expires_at": NOON + timedelta(minutes=15),
    }
    return _add(connection, credit_reservations, values | changes)


def _spend(connection: Connection, grant: uuid.UUID, **changes: Any) -> uuid.UUID:
    values = {
        "workspace_id": WORKSPACE,
        "grant_id": grant,
        "type": "spend",
        "amount_millicredits": -44,
    }
    return _add(connection, credit_transactions, values | changes)


def test_gecerli_kayitlar_yazilir(connection: Connection) -> None:
    _grant(connection, source="trial", source_ref=WORKSPACE, note=None)
    grant = _grant(connection, expires_at=NOON + timedelta(days=1))
    _reservation(connection)
    settled = _reservation(connection, **SETTLED)

    _spend(connection, grant, reservation_id=settled)
    _spend(connection, grant, type="revoke", note="Yanlış hesap")

    assert len(connection.execute(select(credit_transactions)).all()) == 2


@pytest.mark.parametrize(
    "changes",
    [
        {"amount_millicredits": 0},
        {"source": "gift"},
        {"source": "trial"},
        {"expires_at": NOON},
    ],
    ids=["tutar sıfır", "bilinmeyen kaynak", "kaynağın kaydı yok", "baştan süresi dolmuş"],
)
def test_bozuk_kredi_girisi_reddedilir(connection: Connection, changes: dict[str, Any]) -> None:
    with pytest.raises(IntegrityError):
        _grant(connection, **changes)


def test_bir_alana_iki_hos_geldin_kredisi_yazilamaz(connection: Connection) -> None:
    _grant(connection, source="trial", source_ref=WORKSPACE)

    with pytest.raises(IntegrityError):
        _grant(connection, source="trial", source_ref=WORKSPACE)


@pytest.mark.parametrize(
    "changes",
    [
        {"source": "video"},
        {"status": "done"},
        {"estimated_millicredits": -1},
        {"actual_millicredits": 44},
        SETTLED | {"actual_millicredits": None},
        SETTLED | {"uncovered_millicredits": None},
        {"closed_at": NOON},
        {"status": "cancelled"},
        {"expires_at": NOON},
    ],
    ids=[
        "bilinmeyen kaynak",
        "bilinmeyen durum",
        "eksi tahmin",
        "açıkken gerçek tutar",
        "kesinleşen rezervde tutar yok",
        "kesinleşen rezervde fark yok",
        "açıkken kapanma zamanı",
        "kapalıyken kapanma zamanı yok",
        "baştan süresi dolmuş",
    ],
)
def test_bozuk_rezerv_reddedilir(connection: Connection, changes: dict[str, Any]) -> None:
    with pytest.raises(IntegrityError):
        _reservation(connection, **changes)


def test_bir_cevaba_iki_rezerv_acilamaz(connection: Connection) -> None:
    answer = uuid.uuid4()
    _reservation(connection, ref_id=answer)

    with pytest.raises(IntegrityError):
        _reservation(connection, ref_id=answer)


@pytest.mark.parametrize(
    "changes",
    [
        {"amount_millicredits": 44},
        {"type": "refund"},
        {"reservation_id": None},
        {"type": "revoke"},
    ],
    ids=["artı tutar", "bilinmeyen tür", "rezervsiz harcama", "rezervli geri alma"],
)
def test_bozuk_hareket_reddedilir(connection: Connection, changes: dict[str, Any]) -> None:
    grant = _grant(connection)
    values = {"reservation_id": _reservation(connection, **SETTLED)} | changes

    with pytest.raises(IntegrityError):
        _spend(connection, grant, **values)


def test_bir_cevap_ayni_krediden_iki_kez_dusemez(connection: Connection) -> None:
    first, second = _grant(connection), _grant(connection)
    reservation = _reservation(connection, **SETTLED)
    _spend(connection, first, reservation_id=reservation)
    # Tutar iki krediye bölünebilir.
    _spend(connection, second, reservation_id=reservation)

    with pytest.raises(IntegrityError):
        _spend(connection, first, reservation_id=reservation)


def test_bir_kredinin_suresi_iki_kez_dolamaz(connection: Connection) -> None:
    grant = _grant(connection)
    _spend(connection, grant, type="expire")

    with pytest.raises(IntegrityError):
        _spend(connection, grant, type="expire")


def test_hareket_baska_alanin_kredisinden_dusemez(connection: Connection) -> None:
    grant = _grant(connection, workspace_id=uuid.uuid4())

    with pytest.raises(IntegrityError):
        _spend(connection, grant, type="revoke")


def test_harcama_baska_alanin_rezervine_baglanamaz(connection: Connection) -> None:
    reservation = _reservation(connection, workspace_id=uuid.uuid4(), **SETTLED)

    with pytest.raises(IntegrityError):
        _spend(connection, _grant(connection), reservation_id=reservation)


@pytest.mark.parametrize("table", [credit_grants, credit_transactions], ids=lambda t: t.name)
@pytest.mark.parametrize("change", ["tutar", "not", "silme", "boşaltma"])
def test_defter_satiri_degistirilemez(connection: Connection, table: Table, change: str) -> None:
    _spend(connection, _grant(connection), type="revoke", note="Yanlış hesap")
    statements: dict[str, Executable] = {
        "tutar": update(table).values(amount_millicredits=table.c.amount_millicredits * 2),
        "not": update(table).values(note="Başka neden"),
        "silme": delete(table),
        "boşaltma": text(f"TRUNCATE {table.name} CASCADE"),
    }

    with pytest.raises(DBAPIError, match="append-only"):
        connection.execute(statements[change])


@pytest.mark.parametrize("table", [credit_grants, credit_transactions], ids=lambda t: t.name)
def test_hesap_silinince_not_temizlenebilir(connection: Connection, table: Table) -> None:
    _spend(connection, _grant(connection), type="revoke", note="Yanlış hesap")

    connection.execute(update(table).values(note=None))

    assert connection.scalar(select(table.c.note)) is None


def test_not_temizlenirken_tutar_degistirilemez(connection: Connection) -> None:
    _grant(connection)

    with pytest.raises(DBAPIError, match="append-only"):
        connection.execute(update(credit_grants).values(note=None, amount_millicredits=1))


def _spending(connection: Connection, **changes: Any) -> None:
    values = {
        "source": "chat",
        "ref_id": uuid.uuid4(),
        "workspace_id": WORKSPACE,
        "max_duration_seconds": 300,
        "day": NOON.date(),
        "is_free": False,
        "estimated_cost": 4_400,
        "counted_cost": 4_400,
        "status": "open",
        "created_at": NOON,
        "expires_at": NOON + timedelta(minutes=15),
    }
    connection.execute(insert(spendings).values(values | changes))


# İptal rezervden önce gelince yazılan satır: işin sahibi henüz bilinmez.
TRACE = {
    "workspace_id": None,
    "max_duration_seconds": None,
    "estimated_cost": 0,
    "counted_cost": 0,
    "status": "cancelled",
    "expires_at": NOON,
}


@pytest.mark.parametrize(
    ("trace", "event"),
    [
        ({}, {"workspace_id": WORKSPACE}),
        ({}, {"trial_session_id": uuid.uuid4(), "is_free": True}),
        ({"source": "media"}, {"workspace_id": WORKSPACE, "kind": "image"}),
    ],
    ids=["üye", "misafir", "görsel"],
)
def test_iptal_izine_sonradan_gercek_harcama_yazilabilir(
    connection: Connection, trace: dict[str, Any], event: dict[str, Any]
) -> None:
    _spending(connection, **TRACE, **trace)

    reported = {"status": "reported", "reported_cost": 900, "counted_cost": 900}
    connection.execute(update(spendings).values(**reported, **event))

    assert connection.scalar(select(spendings.c.counted_cost)) == 900


@pytest.mark.parametrize(
    "changes",
    [
        {"source": "video"},
        {"status": "settled"},
        {"workspace_id": None},
        {"trial_session_id": uuid.uuid4()},
        {"kind": "image"},
        {"source": "media"},
        {"source": "media", "kind": "audio"},
        {"estimated_cost": -1},
        {"counted_cost": -1},
        {"status": "reported"},
        {"reported_cost": 1},
        {"source": "model", "status": "reported", "reported_cost": 1},
        {"source": "model", "workspace_id": None},
    ],
    ids=[
        "bilinmeyen kaynak",
        "bilinmeyen durum",
        "sahipsiz",
        "iki sahipli",
        "sohbette görsel türü",
        "türü olmayan görsel",
        "bilinmeyen tür",
        "eksi tahmin",
        "eksi sayılan tutar",
        "tutarı olmayan sonuç",
        "sonuçsuz tutar",
        "sahibi olan model isteği",
        "sonucu olmayan model isteği",
    ],
)
def test_bozuk_fren_kaydi_reddedilir(connection: Connection, changes: dict[str, Any]) -> None:
    with pytest.raises(IntegrityError):
        _spending(connection, **changes)
