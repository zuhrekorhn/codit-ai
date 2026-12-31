"""Olay tüketicisi: gelen olay bir kez işlenir, sonucu ack, geri koy ya da DLQ olur.

Testler gerçek PostgreSQL'de çalışır, RabbitMQ'ya ihtiyaç duymaz. process_event mesajın
gövdesini ve başlıklarını alır, RabbitMQ'ya ne cevap verileceğini döner.
"""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from codit_platform.consumer import (
    Event,
    Outcome,
    PermanentEventError,
    process_event,
    processed_events_table,
)
from codit_platform.db import NAMING_CONVENTION, create_engine
from codit_platform.outbox import outbox_table, write_event
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy import Column, Integer, MetaData, Table, func, insert, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

pytestmark = pytest.mark.anyio

# Sözleşmedeki örnek olay: user.deleted, sürüm 1.
EXAMPLE = json.loads(
    (
        Path(__file__).resolve().parents[3]
        / "contracts"
        / "events"
        / "examples"
        / "user.deleted.v1"
        / "valid.json"
    ).read_text(encoding="utf-8")
)

metadata = MetaData(naming_convention=NAMING_CONVENTION)
processed = processed_events_table(metadata)
# İşleyicinin yazdığı iş verisinin yerini tutan bir tablo.
things = Table("tbl_things", metadata, Column("id", Integer, primary_key=True))
outbox = outbox_table(metadata)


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


def _body(**changes: Any) -> bytes:
    """Örnek olayın her seferinde yeni bir event_id taşıyan kopyası."""
    return json.dumps({**EXAMPLE, "event_id": str(uuid.uuid4()), **changes}).encode()


class Recorder:
    """Kendisine gelen olayları sırayla saklayan bir işleyici."""

    def __init__(self) -> None:
        self.events: list[Event] = []

    async def __call__(self, session: AsyncSession, event: Event) -> None:
        self.events.append(event)


async def _processed_ids(engine: AsyncEngine) -> list[str]:
    async with AsyncSession(engine) as session:
        return [str(i) for i in (await session.execute(select(processed.c.event_id))).scalars()]


async def test_olay_bir_kez_islenir_ve_kaydedilir(engine: AsyncEngine) -> None:
    handler = Recorder()
    body = _body()

    outcome = await process_event(engine, processed, body, {}, {("user.deleted", 1): handler})

    (event,) = handler.events
    assert outcome is Outcome.ACK
    assert str(event.event_id) == json.loads(body)["event_id"]
    assert event.payload == EXAMPLE["payload"]
    assert await _processed_ids(engine) == [json.loads(body)["event_id"]]


async def test_tekrar_gelen_olay_islenmez(engine: AsyncEngine) -> None:
    handler = Recorder()
    body = _body()
    handlers = {("user.deleted", 1): handler}

    await process_event(engine, processed, body, {}, handlers)
    outcome = await process_event(engine, processed, body, {}, handlers)

    assert outcome is Outcome.ACK
    assert len(handler.events) == 1


async def test_baska_turde_olay_ayni_kimligi_kullanirsa_dlqya_gider(engine: AsyncEngine) -> None:
    # Kimlik her olayda tektir. Bir servis gördüğü bir kimliği kendi olayında kullanırsa
    # asıl olay "tekrar" sanılıp sessizce atlanmamalı, elle bakılmak üzere ayrılmalı.
    handler = Recorder()
    handlers = {("media.completed", 1): Recorder(), ("user.deleted", 1): handler}
    event_id = str(uuid.uuid4())

    await process_event(
        engine, processed, _body(event_id=event_id, event_type="media.completed"), {}, handlers
    )
    outcome = await process_event(engine, processed, _body(event_id=event_id), {}, handlers)

    assert outcome is Outcome.DEAD_LETTER
    assert handler.events == []


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({"baska": b"\xff\xfe"}, id="baska_baslik"),
        pytest.param({"traceparent": b"\xff\xfe"}, id="traceparent"),
        pytest.param({"traceparent": ["liste"]}, id="traceparent_yazi_degil"),
    ],
)
async def test_basligi_bozuk_olay_yine_islenir(
    engine: AsyncEngine, headers: dict[str, Any]
) -> None:
    # Başlık yalnızca izi taşır. Okunamıyorsa olay izsiz işlenir.
    handler = Recorder()

    outcome = await process_event(
        engine, processed, _body(), headers, {("user.deleted", 1): handler}
    )

    assert outcome is Outcome.ACK
    assert len(handler.events) == 1


async def _count(engine: AsyncEngine, table: Table) -> int:
    async with AsyncSession(engine) as session:
        return int((await session.execute(select(func.count()).select_from(table))).scalar_one())


async def test_isleyici_hata_verirse_her_sey_geri_alinir_ve_olay_geri_konur(
    engine: AsyncEngine,
) -> None:
    async def failing(session: AsyncSession, event: Event) -> None:
        await session.execute(insert(things).values(id=1))
        raise RuntimeError("işleyici düştü")

    body = _body()

    outcome = await process_event(engine, processed, body, {}, {("user.deleted", 1): failing})

    assert outcome is Outcome.RETRY
    assert await _count(engine, things) == 0
    assert await _count(engine, processed) == 0
    # Olay tekrar gelince bu kez işlenir.
    retry = await process_event(engine, processed, body, {}, {("user.deleted", 1): Recorder()})
    assert retry is Outcome.ACK


async def test_hic_islenemeyecek_olay_dlqya_gider(engine: AsyncEngine) -> None:
    async def permanent(session: AsyncSession, event: Event) -> None:
        raise PermanentEventError("bu kullanıcı hiç yok")

    outcome = await process_event(engine, processed, _body(), {}, {("user.deleted", 1): permanent})

    assert outcome is Outcome.DEAD_LETTER
    assert await _count(engine, processed) == 0


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b"{bozuk", id="json_degil"),
        pytest.param(_body(event_id="kimlik-degil"), id="event_id_uuid_degil"),
        pytest.param(_body(event_version=0), id="surum_sifir"),
        pytest.param(_body(trace_id="ABC"), id="trace_id_bozuk"),
        pytest.param(json.dumps({"event_type": "user.deleted"}).encode(), id="alan_eksik"),
        pytest.param(_body(event_type="user.registered"), id="isleyicisi_yok"),
    ],
)
async def test_bozuk_ya_da_bilinmeyen_olay_dlqya_gider(engine: AsyncEngine, body: bytes) -> None:
    handler = Recorder()

    outcome = await process_event(engine, processed, body, {}, {("user.deleted", 1): handler})

    assert outcome is Outcome.DEAD_LETTER
    assert handler.events == []


async def test_desteklenmeyen_surum_islenmeden_onaylanir(engine: AsyncEngine) -> None:
    # Yayınlayan v1 ile v2'yi birlikte gönderir. Servis yalnızca v1'i işler.
    handler = Recorder()

    outcome = await process_event(
        engine, processed, _body(event_version=2), {}, {("user.deleted", 1): handler}
    )

    assert outcome is Outcome.ACK
    assert handler.events == []
    assert await _count(engine, processed) == 0


async def test_sureyi_asan_isleyici_geri_alinir_ve_olay_geri_konur(engine: AsyncEngine) -> None:
    async def slow(session: AsyncSession, event: Event) -> None:
        await session.execute(insert(things).values(id=1))
        await asyncio.sleep(10)

    outcome = await process_event(
        engine, processed, _body(), {}, {("user.deleted", 1): slow}, handler_timeout=0.2
    )

    assert outcome is Outcome.RETRY
    assert await _count(engine, things) == 0
    assert await _count(engine, processed) == 0


async def test_veritabani_yokken_olay_geri_konmaz_beklenir(engine: AsyncEngine) -> None:
    # Kapalı bir porta bağlanan engine: veritabanı çökmüş gibi davranır. Olay deneme hakkı
    # yemesin diye geri konmaz, süreç içinde beklenip yeniden denenir. Durdurulunca
    # deneme hakkı yemeden bırakılır.
    down = create_engine("postgresql+psycopg://codit:parola@127.0.0.1:1/yok")
    handler = Recorder()
    stop = asyncio.Event()

    task = asyncio.create_task(
        process_event(down, processed, _body(), {}, {("user.deleted", 1): handler}, stop=stop)
    )
    await asyncio.sleep(1.5)
    still_waiting = not task.done()
    stop.set()
    outcome = await asyncio.wait_for(task, timeout=5)
    await down.dispose()

    assert still_waiting
    assert outcome is Outcome.RELEASE
    assert handler.events == []


async def test_ayni_olay_ayni_anda_iki_kez_gelirse_bir_kez_islenir(engine: AsyncEngine) -> None:
    # İkinci oturumun INSERT'i birincinin commit'ini bekler, sonra çakışır ve olayı atlar.
    calls = 0

    async def slow(session: AsyncSession, event: Event) -> None:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.3)

    body = _body()
    handlers = {("user.deleted", 1): slow}

    outcomes = await asyncio.gather(
        process_event(engine, processed, body, {}, handlers),
        process_event(engine, processed, body, {}, handlers),
    )

    assert list(outcomes) == [Outcome.ACK, Outcome.ACK]
    assert calls == 1


async def test_isleyicinin_yazdigi_olay_gelen_olayin_izini_surdurur(engine: AsyncEngine) -> None:
    # Mesajın traceparent başlığı yayınlayanın gönderim adımını gösterir. İşleme adımı onun
    # altında açılır. İşleyicinin outbox'a yazdığı yeni olay da aynı izde kalır.
    provider = TracerProvider()
    spans = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(spans))
    traceparent = "00-6d014b5799d56fc8c5e0141f20206958-1a2b3c4d5e6f7a8b-01"

    async def forward(session: AsyncSession, event: Event) -> None:
        await write_event(session, outbox, event_type="chat.cleared", event_version=1, payload={})

    await process_event(
        engine,
        processed,
        _body(),
        {"traceparent": traceparent},
        {("user.deleted", 1): forward},
        tracer=provider.get_tracer("test"),
    )

    (span,) = spans.get_finished_spans()
    async with AsyncSession(engine) as session:
        stored = str((await session.execute(select(outbox.c.traceparent))).scalar_one())
    assert span.name == "user.deleted process"
    assert span.kind == trace.SpanKind.CONSUMER
    assert span.parent is not None
    assert f"{span.parent.span_id:016x}" == "1a2b3c4d5e6f7a8b"
    assert stored.split("-")[1] == "6d014b5799d56fc8c5e0141f20206958"
    assert stored.split("-")[2] == f"{span.context.span_id:016x}"
