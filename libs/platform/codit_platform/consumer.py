"""Olay tüketicisi: kuyruktan gelen olayı bir kez işler.

Teslim "en az bir kez"dir, aynı olay birden fazla gelebilir (outbox_relay.py). Bu yüzden
olayın kimliği, işleyicinin yazdığı iş verisiyle aynı transaction'da tbl_processed_events
tablosuna yazılır. Kimlik zaten varsa olay daha önce işlenmiştir ve atlanır.

Kimlik işleyiciden önce yazılır. Aynı olay iki tüketiciye aynı anda düşerse ikincinin
INSERT'i birincinin transaction'ını bekler. Birinci commit ederse ikinci çakışır ve atlar.
Birinci geri alınırsa ikinci olayı işler. Ayrıca kilit tutmak gerekmez.

process_event RabbitMQ'yu bilmez. Mesajın gövdesini ve başlıklarını alır, RabbitMQ'ya ne
cevap verileceğini döner. Kurallar contracts/events/README.md, "İşlenemeyen olaylar":

- ACK: olay işlendi, daha önce işlenmişti ya da servis bu sürümü desteklemiyor.
- REQUEUE: işleyici hata verdi ya da süreyi aştı. RabbitMQ olayı tekrar verir, beşinci
  denemeden sonra ölü mektup kuyruğuna (DLQ) taşır.
- REJECT: olay hiç işlenemez (bozuk zarf, işleyici yok, PermanentEventError). Beklemeden
  DLQ'ya gider.

Veritabanına ulaşılamıyorsa sorun olayda değildir. Olay geri konmaz, deneme hakkı yemesin
diye süreç içinde artan aralıklarla yeniden denenir.
"""

import asyncio
import contextlib
import enum
import logging
import uuid
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime
from typing import Annotated, Any

import psycopg
from opentelemetry import trace
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import Column, DateTime, MetaData, Table, Text, func, select
from sqlalchemy import exc as sa_exc
from sqlalchemy.dialects.postgresql import UUID, insert
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

logger = logging.getLogger(__name__)
_tracer = trace.get_tracer(__name__)
_propagator = TraceContextTextMapPropagator()

# Bir olayın işlenmesi (kayıt, işleyici, commit) en fazla bu kadar sürer.
HANDLER_TIMEOUT_SECONDS = 30.0
# Veritabanına ulaşılamazken yeniden denemeden önce beklenen ilk ve en uzun süre.
INFRA_RETRY_FIRST_SECONDS = 1.0
INFRA_RETRY_MAX_SECONDS = 30.0

# Bağlantının kendisinden kaynaklanan PostgreSQL hata kodları. 08: bağlantı hatası,
# 57P01-03: sunucu kapanıyor ya da henüz açılmadı, 53300: bağlantı sayısı doldu.
_INFRA_SQLSTATES = {"57P01", "57P02", "57P03", "53300"}


class Outcome(enum.Enum):
    """RabbitMQ'ya verilecek cevap."""

    ACK = "ack"
    REQUEUE = "requeue"
    REJECT = "reject"


class PermanentEventError(Exception):
    """İşleyici bu olayın hiç işlenemeyeceğini bildirir. Olay beklemeden DLQ'ya gider."""


class Event(BaseModel):
    """Olay zarfı (contracts/events/envelope.schema.json).

    Zarfta tanımlı olmayan alanlar yok sayılır. Şemalar dinleyen tarafta esnektir.
    """

    model_config = ConfigDict(frozen=True)

    event_id: uuid.UUID
    event_type: Annotated[str, Field(pattern=r"^[a-z]+\.[a-z_]+$")]
    event_version: Annotated[int, Field(ge=1)]
    occurred_at: datetime
    producer: str
    trace_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
    payload: dict[str, Any]


# İşleyici olayı çağıranın session'ıyla işler. Commit etmez, commit'i process_event yapar.
# Böylece iş verisi ile "işlendi" kaydı birlikte kaydedilir ya da birlikte geri alınır.
Handler = Callable[[AsyncSession, Event], Awaitable[None]]
# İşleyiciler (olay türü, sürüm) ile eşleşir. Servis bir türün yalnızca bir sürümünü işler.
Handlers = Mapping[tuple[str, int], Handler]


def processed_events_table(metadata: MetaData) -> Table:
    """tbl_processed_events tablosunu servisin kendi metadata'sına ekler.

    Tablo her servisin kendi veritabanında durur, tanımı ise tek yerdedir.
    Sütunların açıklaması services/chat/SCHEMA.md dosyasında.
    """
    return Table(
        "tbl_processed_events",
        metadata,
        Column("event_id", UUID(as_uuid=True), primary_key=True),
        Column("event_type", Text, nullable=False),
        Column("processed_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    )


def _is_infrastructure(error: Exception) -> bool:
    """Hata olaydan değil, veritabanına ulaşamamaktan mı kaynaklanıyor?"""
    if isinstance(error, sa_exc.TimeoutError):  # bağlantı havuzu dolu
        return True
    if not isinstance(error, sa_exc.DBAPIError):
        return False
    if error.connection_invalidated:
        return True
    if not isinstance(error.orig, psycopg.OperationalError):
        return False
    # Sunucuya hiç ulaşılamadıysa hata kodu yoktur. Sorgu iptali (57014) gibi kodlar
    # bağlantıdan değil sorgudan gelir, onlar işleyici hatası sayılır.
    sqlstate = error.orig.sqlstate
    return sqlstate is None or sqlstate.startswith("08") or sqlstate in _INFRA_SQLSTATES


async def _handle(
    engine: AsyncEngine, table: Table, event: Event, handler: Handler, statement_timeout_ms: int
) -> None:
    async with AsyncSession(engine) as session, session.begin():
        # Asılı kalan bir sorgu veritabanında da kesilsin. true: yalnızca bu transaction.
        await session.execute(
            select(func.set_config("statement_timeout", str(statement_timeout_ms), True))
        )
        inserted = (
            await session.execute(
                insert(table)
                .values(event_id=event.event_id, event_type=event.event_type)
                .on_conflict_do_nothing()
                .returning(table.c.event_id)
            )
        ).first()
        if inserted is None:
            logger.info("consumer.duplicate", extra={"event_id": str(event.event_id)})
            return
        await handler(session, event)


async def process_event(
    engine: AsyncEngine,
    table: Table,
    body: bytes,
    headers: Mapping[str, Any],
    handlers: Handlers,
    *,
    stop: asyncio.Event | None = None,
    handler_timeout: float = HANDLER_TIMEOUT_SECONDS,
    tracer: trace.Tracer = _tracer,
) -> Outcome:
    """Tek bir olayı işler ve RabbitMQ'ya verilecek cevabı döner.

    Veritabanına ulaşılamazsa stop işaretlenene kadar bekleyip yeniden dener. stop
    işaretlenirse olay geri konur. stop verilmezse veritabanı gelene kadar bekler.
    Log'a olayın içeriği (payload) yazılmaz, yalnızca kimliği ve türü yazılır.
    """
    try:
        event = Event.model_validate_json(body)
    except ValidationError as error:
        logger.error("consumer.invalid_event", extra={"errors": error.error_count()})
        return Outcome.REJECT

    log = {
        "event_id": str(event.event_id),
        "event_type": event.event_type,
        "event_version": event.event_version,
    }
    handler = handlers.get((event.event_type, event.event_version))
    if handler is None:
        if any(event_type == event.event_type for event_type, _ in handlers):
            # İki sürüm birlikte gönderilirken öbür sürümün kopyası işlenir.
            logger.warning("consumer.unsupported_version", extra=log)
            return Outcome.ACK
        logger.error("consumer.no_handler", extra=log)
        return Outcome.REJECT

    # İşleme adımı, yayınlayanın gönderim adımının altında açılır. İşleyicinin outbox'a
    # yazdığı yeni olay da bu adımın izini taşır.
    carrier = {key: str(value) for key, value in headers.items()}
    stop = stop or asyncio.Event()
    delay = INFRA_RETRY_FIRST_SECONDS
    with tracer.start_as_current_span(
        f"{event.event_type} process",
        context=_propagator.extract(carrier),
        kind=trace.SpanKind.CONSUMER,
        attributes={
            "messaging.system": "rabbitmq",
            "messaging.operation.type": "process",
            "messaging.message.id": str(event.event_id),
        },
    ):
        while True:
            try:
                async with asyncio.timeout(handler_timeout):
                    await _handle(engine, table, event, handler, int(handler_timeout * 1000))
            except PermanentEventError:
                logger.error("consumer.permanent_failure", extra=log)
                return Outcome.REJECT
            except TimeoutError:
                logger.error("consumer.handler_timeout", extra=log)
                return Outcome.REQUEUE
            except Exception as error:
                if not _is_infrastructure(error):
                    logger.error(
                        "consumer.handler_failed", extra={**log, "error": type(error).__name__}
                    )
                    return Outcome.REQUEUE
                logger.warning(
                    "consumer.database_unavailable",
                    extra={**log, "error": type(error).__name__, "retry_in_seconds": delay},
                )
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), delay)
                if stop.is_set():
                    return Outcome.REQUEUE
                delay = min(delay * 2, INFRA_RETRY_MAX_SECONDS)
            else:
                return Outcome.ACK
