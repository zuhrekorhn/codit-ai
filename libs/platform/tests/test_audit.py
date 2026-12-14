"""Admin denetim kaydı: kayıt, değişiklikle aynı transaction'da yazılır ve sonradan değişmez."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Mapping
from typing import Any

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.operations import Operations
from codit_platform.audit import (
    audit_logs_table,
    create_audit_logs_table,
    drop_audit_logs_table,
    write_audit_log,
)
from codit_platform.db import NAMING_CONVENTION, create_engine
from opentelemetry.sdk.trace import TracerProvider
from sqlalchemy import Column, Connection, Integer, MetaData, Table, func, insert, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

pytestmark = pytest.mark.anyio

ADMIN = uuid.UUID("018f0000-0000-7000-8000-000000000001")
MODEL = "018f0000-0000-7000-8000-000000000002"

audit_metadata = MetaData(naming_convention=NAMING_CONVENTION)
audit_logs = audit_logs_table(audit_metadata)
# Kayıtla birlikte değişen iş verisinin yerini tutan bir tablo.
things = Table("tbl_things", MetaData(), Column("id", Integer, primary_key=True))


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


def _create(connection: Connection) -> None:
    with Operations.context(MigrationContext.configure(connection)):
        create_audit_logs_table()


def _drop(connection: Connection) -> None:
    with Operations.context(MigrationContext.configure(connection)):
        drop_audit_logs_table()


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    """Tablo, servislerin migration'larındaki yardımcıyla açılır. Korumalar da onunla gelir."""
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(_create)
        await connection.run_sync(things.create)
    yield engine
    await engine.dispose()


async def _write(
    session: AsyncSession,
    *,
    actor_user_id: uuid.UUID | None = ADMIN,
    actor_roles: frozenset[str] = frozenset({"admin"}),
    action: str = "model.updated",
    before: Mapping[str, Any] | None = None,
    after: Mapping[str, Any] | None = None,
) -> bool:
    return await write_audit_log(
        session,
        audit_logs,
        actor_user_id=actor_user_id,
        actor_roles=actor_roles,
        action=action,
        target_type="model",
        target_id=MODEL,
        before=before,
        after=after,
    )


async def _rows(engine: AsyncEngine) -> list[dict[str, Any]]:
    async with AsyncSession(engine) as session:
        query = select(audit_logs).order_by(audit_logs.c.occurred_at, audit_logs.c.id)
        return [dict(row) for row in (await session.execute(query)).mappings()]


async def test_kim_neyi_neyle_degistirdi_yazilir(engine: AsyncEngine) -> None:
    async with AsyncSession(engine) as session, session.begin():
        written = await _write(session, before={"name": "Eski"}, after={"name": "Yeni"})

    (row,) = await _rows(engine)
    assert written
    assert row["id"].version == 7
    assert row["occurred_at"].tzinfo is not None
    assert (row["actor_type"], row["actor_user_id"], row["actor_roles"]) == (
        "user",
        ADMIN,
        ["admin"],
    )
    assert (row["action"], row["target_type"], row["target_id"]) == (
        "model.updated",
        "model",
        MODEL,
    )
    assert (row["before"], row["after"]) == ({"name": "Eski"}, {"name": "Yeni"})


async def test_degisiklik_geri_alinirsa_kayit_da_kalmaz(engine: AsyncEngine) -> None:
    async def change() -> None:
        async with AsyncSession(engine) as session, session.begin():
            await session.execute(insert(things).values(id=1))
            await _write(session, after={"name": "Yeni"})
            raise RuntimeError("iş yarıda kaldı")

    with pytest.raises(RuntimeError):
        await change()

    assert await _rows(engine) == []


async def test_kayit_yazilamazsa_degisiklik_de_kalmaz(engine: AsyncEngine) -> None:
    async def change() -> None:
        async with AsyncSession(engine) as session, session.begin():
            await session.execute(insert(things).values(id=1))
            # target_id boş olamaz, kaydı veritabanı reddeder.
            await session.execute(
                insert(audit_logs).values(
                    actor_type="system", actor_roles=[], action="a.b", target_type="model"
                )
            )

    with pytest.raises(IntegrityError):
        await change()

    async with AsyncSession(engine) as session:
        count = await session.execute(select(func.count()).select_from(things))
        assert count.scalar_one() == 0


async def test_hicbir_sey_degismediyse_satir_yazilmaz(engine: AsyncEngine) -> None:
    async with AsyncSession(engine) as session, session.begin():
        written = await _write(session, before={"name": "Aynı"}, after={"name": "Aynı"})

    assert not written
    assert await _rows(engine) == []


async def test_yalnizca_degisen_alanlar_yazilir(engine: AsyncEngine) -> None:
    async with AsyncSession(engine) as session, session.begin():
        await _write(
            session,
            before={"name": "Eski", "status": "test"},
            after={"name": "Yeni", "status": "test"},
        )

    (row,) = await _rows(engine)
    assert (row["before"], row["after"]) == ({"name": "Eski"}, {"name": "Yeni"})


async def test_iki_tarafin_alanlari_farkliysa_yazilmaz(engine: AsyncEngine) -> None:
    # Bir alan tek tarafta unutulursa kayıt eksik kalırdı.
    async with AsyncSession(engine) as session:
        with pytest.raises(ValueError, match="status"):
            await _write(session, before={"name": "Eski"}, after={"name": "Yeni", "status": "test"})


async def test_icerik_goruntulemede_onceki_ve_sonraki_deger_bostur(engine: AsyncEngine) -> None:
    async with AsyncSession(engine) as session, session.begin():
        assert await _write(session, action="conversation.content_viewed")

    async with AsyncSession(engine) as session:
        # JSON'daki null değil, gerçekten boş.
        empty = audit_logs.c.before.is_(None) & audit_logs.c.after.is_(None)
        assert (await session.execute(select(audit_logs.c.id).where(empty))).first() is not None


async def test_zamanlanmis_is_sistem_olarak_yazilir(engine: AsyncEngine) -> None:
    async with AsyncSession(engine) as session, session.begin():
        await _write(
            session, actor_user_id=None, actor_roles=frozenset(), after={"status": "inactive"}
        )

    (row,) = await _rows(engine)
    assert (row["actor_type"], row["actor_user_id"], row["actor_roles"]) == ("system", None, [])


async def test_keycloak_in_kendi_rolleri_yazilmaz(engine: AsyncEngine) -> None:
    roles = frozenset({"user", "offline_access", "admin", "default-roles-codit"})
    async with AsyncSession(engine) as session, session.begin():
        await _write(session, actor_roles=roles, after={"name": "Yeni"})

    (row,) = await _rows(engine)
    assert row["actor_roles"] == ["admin", "user"]


async def test_kayit_istegin_izini_tasir(engine: AsyncEngine) -> None:
    tracer = TracerProvider().get_tracer("test")
    with tracer.start_as_current_span("istek") as span:
        async with AsyncSession(engine) as session, session.begin():
            await _write(session, after={"name": "Yeni"})

    (row,) = await _rows(engine)
    assert row["trace_id"] == f"{span.get_span_context().trace_id:032x}"


@pytest.mark.parametrize("action", ["ModelUpdated", "model", "model.Updated", "model.updated\n"])
async def test_islem_adi_bicime_uymazsa_yazilmaz(engine: AsyncEngine, action: str) -> None:
    async with AsyncSession(engine) as session:
        with pytest.raises(ValueError, match="action"):
            await _write(session, action=action)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE tbl_audit_logs SET action = 'model.hidden'",
        "DELETE FROM tbl_audit_logs",
        "TRUNCATE tbl_audit_logs",
    ],
)
async def test_yazilan_kayit_degistirilemez_ve_silinemez(
    engine: AsyncEngine, statement: str
) -> None:
    async with AsyncSession(engine) as session, session.begin():
        await _write(session, after={"name": "Yeni"})
    before = await _rows(engine)

    async with AsyncSession(engine) as session:
        with pytest.raises(DBAPIError, match="tbl_audit_logs is append-only"):
            await session.execute(text(statement))

    assert await _rows(engine) == before


@pytest.mark.parametrize(
    ("actor_type", "actor_user_id"), [("user", None), ("system", ADMIN), ("robot", ADMIN)]
)
async def test_islemi_yapan_belirsiz_kalamaz(
    engine: AsyncEngine, actor_type: str, actor_user_id: uuid.UUID | None
) -> None:
    row: dict[str, Any] = {
        "actor_type": actor_type,
        "actor_user_id": actor_user_id,
        "actor_roles": [],
        "action": "model.updated",
        "target_type": "model",
        "target_id": MODEL,
    }
    async with AsyncSession(engine) as session:
        with pytest.raises(IntegrityError):
            await session.execute(insert(audit_logs).values(row))


async def test_migration_yardimcisi_tablo_tanimiyla_uyusur(empty_database_url: str) -> None:
    def differences(connection: Connection) -> list[Any]:
        return list(compare_metadata(MigrationContext.configure(connection), audit_metadata))

    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(_create)
        assert await connection.run_sync(differences) == []
        await connection.run_sync(_drop)
        # Geride tetikleyicinin fonksiyonu da kalmaz.
        left = "SELECT count(*) FROM pg_proc WHERE proname = 'reject_audit_log_change'"
        assert (await connection.execute(text(left))).scalar_one() == 0
        await connection.run_sync(_create)
    await engine.dispose()
