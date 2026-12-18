"""Outbox yazıcı: olay, iş verisiyle aynı transaction'da tbl_outbox'a yazılır."""

import asyncio
import re
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
from codit_platform.db import NAMING_CONVENTION, create_engine
from codit_platform.outbox import outbox_table, write_event
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy import Column, Integer, MetaData, Table, func, insert, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

pytestmark = pytest.mark.anyio

# W3C traceparent: sürüm-izkimliği-adımkimliği-bayraklar
TRACEPARENT = re.compile(r"^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$")

metadata = MetaData(naming_convention=NAMING_CONVENTION)
outbox = outbox_table(metadata)
# Olayla birlikte yazılan iş verisinin yerini tutan bir tablo.
things = Table("tbl_things", metadata, Column("id", Integer, primary_key=True))


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


async def _count(engine: AsyncEngine, table: Table) -> int:
    async with AsyncSession(engine) as session:
        return (await session.execute(select(func.count()).select_from(table))).scalar_one()


async def _write(session: AsyncSession, **overrides: Any) -> uuid.UUID:
    fields: dict[str, Any] = {
        "event_type": "message.completed",
        "event_version": 1,
        "payload": {"message_id": "m-1", "input_tokens": 120},
    }
    fields.update(overrides)
    return await write_event(session, outbox, **fields)


async def test_olay_is_verisiyle_birlikte_kaydedilir(engine: AsyncEngine) -> None:
    async with AsyncSession(engine) as session, session.begin():
        await session.execute(insert(things).values(id=1))
        event_id = await _write(session)

    async with AsyncSession(engine) as session:
        row = (await session.execute(select(outbox))).one()
    assert row.id == event_id
    assert row.event_type == "message.completed"
    assert row.event_version == 1
    assert row.payload == {"message_id": "m-1", "input_tokens": 120}
    assert TRACEPARENT.match(row.traceparent)
    assert row.created_at is not None
    assert row.published_at is None
    assert await _count(engine, things) == 1


async def _write_then_fail(engine: AsyncEngine) -> None:
    """İş verisini ve olayı yazar, sonra commit'ten önce hata verir."""
    async with AsyncSession(engine) as session, session.begin():
        await session.execute(insert(things).values(id=1))
        await _write(session)
        raise RuntimeError("iş kuralı hata verdi")


async def test_transaction_geri_alinirsa_olay_da_yazilmaz(engine: AsyncEngine) -> None:
    # Desenin amacı bu: iş verisi kaydedilmediyse haberi de gitmemeli.
    with pytest.raises(RuntimeError):
        await _write_then_fail(engine)

    assert await _count(engine, outbox) == 0
    assert await _count(engine, things) == 0


async def test_write_event_commit_etmez(engine: AsyncEngine) -> None:
    async with AsyncSession(engine) as session:
        await _write(session)
        await session.rollback()

    assert await _count(engine, outbox) == 0


async def test_istek_icinde_yazilan_olay_istegin_izini_tasir(engine: AsyncEngine) -> None:
    tracer = TracerProvider().get_tracer("test")

    with tracer.start_as_current_span("istek") as span:
        async with AsyncSession(engine) as session, session.begin():
            await _write(session)

    async with AsyncSession(engine) as session:
        traceparent = (await session.execute(select(outbox.c.traceparent))).scalar_one()
    context = span.get_span_context()
    flags = int(context.trace_flags)
    assert traceparent == f"00-{context.trace_id:032x}-{context.span_id:016x}-{flags:02x}"


async def test_iz_yoksa_olay_icin_yeni_bir_iz_acilir(engine: AsyncEngine) -> None:
    # Arka plandaki bir iş (bekçi görev gibi) istek dışında yazar. Zarfta trace_id
    # zorunlu olduğu için olay yine de bir iz taşımalı ve bu iz Tempo'da görünmeli.
    provider = TracerProvider()
    exporter = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))

    async with AsyncSession(engine) as session, session.begin():
        await write_event(
            session,
            outbox,
            event_type="message.failed",
            event_version=1,
            payload={},
            tracer=provider.get_tracer("test"),
        )

    async with AsyncSession(engine) as session:
        traceparent = (await session.execute(select(outbox.c.traceparent))).scalar_one()
    (span,) = exporter.get_finished_spans()
    assert span.name == "outbox.write"
    assert traceparent.split("-")[1] == f"{span.context.trace_id:032x}"


async def test_izleme_kurulmamissa_da_gecerli_bir_iz_yazilir(engine: AsyncEngine) -> None:
    async with AsyncSession(engine) as session, session.begin():
        await write_event(
            session,
            outbox,
            event_type="message.failed",
            event_version=1,
            payload={},
            tracer=trace.NoOpTracer(),
        )

    async with AsyncSession(engine) as session:
        traceparent = (await session.execute(select(outbox.c.traceparent))).scalar_one()
    assert TRACEPARENT.match(traceparent)
    assert traceparent.split("-")[1] != "0" * 32


@pytest.fixture
async def offline_session() -> AsyncIterator[AsyncSession]:
    """Veritabanına hiç bağlanmayan bir oturum.

    Hatalı olay yazılmadan önce reddedilir. Bu testlerde bağlantı açılmaya kalkarsa
    adres geçersiz olduğu için test düşer, yani olayın veritabanına gitmediği de görülür.
    """
    engine = create_engine("postgresql+psycopg://yok:yok@127.0.0.1:1/yok")
    async with AsyncSession(engine) as session:
        yield session
    await engine.dispose()


@pytest.mark.parametrize("event_type", ["MessageCompleted", "message", "message.Completed"])
async def test_olay_adi_zarftaki_bicime_uymazsa_yazilmaz(
    offline_session: AsyncSession, event_type: str
) -> None:
    with pytest.raises(ValueError, match="event_type"):
        await _write(offline_session, event_type=event_type)


async def test_surum_birden_kucukse_yazilmaz(offline_session: AsyncSession) -> None:
    with pytest.raises(ValueError, match="event_version"):
        await _write(offline_session, event_version=0)


async def test_json_a_cevrilemeyen_payload_yazilmaz(offline_session: AsyncSession) -> None:
    # UUID ve tarih nesneleri önce yazıya çevrilmeli. Çevrilmeden yazılsa zarftaki
    # biçim (ör. date-time) bozulabilirdi.
    with pytest.raises(TypeError, match="payload"):
        await _write(offline_session, payload={"message_id": uuid.uuid4()})


async def test_bekletilen_olayin_sirasi_verilen_sureden_sonra_gelir(engine: AsyncEngine) -> None:
    async with AsyncSession(engine) as session, session.begin():
        await _write(session, hold=timedelta(hours=1))

    async with AsyncSession(engine) as session:
        row = (await session.execute(select(outbox))).one()
    assert row.next_attempt_at - row.created_at == timedelta(hours=1)
