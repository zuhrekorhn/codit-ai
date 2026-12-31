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
- RETRY: işleyici hata verdi ya da süreyi aştı. Olay basic.reject ile geri konur, bu bir
  deneme hakkı yer. RabbitMQ olayı 15, 30, 45 ve 60 saniye bekletip tekrar verir, beşinci
  denemeden sonra ölü mektup kuyruğuna (DLQ) taşır. Bekleyen olay serviste yer tutmaz.
- RELEASE: olay işlenmeden bırakıldı (servis kapanıyor). Olay basic.nack ile geri konur,
  deneme hakkı yemez. RabbitMQ 4.3'ten beri nack deneme sayısını artırmıyor.
- DEAD_LETTER: olay hiç işlenemez (bozuk zarf, işleyici yok, kimliği başka türde bir olayda
  kullanılmış, PermanentEventError). Beklemeden DLQ'ya gider.

Olayı, türünü yayınlayan servis göndermemişse run_consumer onu process_event'e vermeden
DLQ'ya gönderir (_from_producer).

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

import aio_pika
import psycopg
from aio_pika.abc import AbstractIncomingMessage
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
# Aynı anda en fazla bu kadar olay işlenir (RabbitMQ prefetch).
PREFETCH = 10
# Kapanışta işlenmekte olan olaylar en fazla bu kadar beklenir. Docker kapatırken
# SIGTERM'den sonra 10 saniye bekler, bu süre onun altında kalır.
SHUTDOWN_TIMEOUT_SECONDS = 8.0

# Bağlantının kendisinden kaynaklanan PostgreSQL hata kodları. 08: bağlantı hatası,
# 57P01-03: sunucu kapanıyor ya da henüz açılmadı, 53300: bağlantı sayısı doldu.
_INFRA_SQLSTATES = {"57P01", "57P02", "57P03", "53300"}


# Olay türü ve onu yayınlayan servis (contracts/events/, producer). Servis RabbitMQ'ya kendi
# adıyla bağlanır, bu yüzden olayı gönderen kullanıcının adı da budur.
EVENT_PRODUCERS: dict[str, str] = {
    "conversation.files_attached": "chat",
    "conversation.purged": "chat",
    "media.completed": "media-jobs",
    "media.failed": "media-jobs",
    "message.completed": "chat",
    "message.failed": "chat",
    "model.tried": "model",
    "user.deleted": "account",
    "user.registered": "account",
}


class Outcome(enum.Enum):
    """RabbitMQ'ya verilecek cevap."""

    ACK = "ack"
    RETRY = "retry"
    RELEASE = "release"
    DEAD_LETTER = "dead_letter"


class PermanentEventError(Exception):
    """İşleyici bu olayın hiç işlenemeyeceğini bildirir. Olay beklemeden DLQ'ya gider."""


class EventIdReusedError(PermanentEventError):
    """Olayın kimliğiyle daha önce başka türde bir olay işlenmiş.

    Kimlik her olayda tektir. Olay "tekrar" sayılıp atlansaydı bir servis, gördüğü bir
    kimliği kendi olayında kullanarak asıl olayın işlenmesini sessizce engelleyebilirdi.
    """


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
            recorded = await session.scalar(
                select(table.c.event_type).where(table.c.event_id == event.event_id)
            )
            # Kayıt o arada temizlendiyse (90 gün) tür boş gelir, olay tekrar sayılır.
            if recorded not in (None, event.event_type):
                raise EventIdReusedError(f"Kimlik {recorded} olayında kullanılmış")
            logger.info("consumer.duplicate", extra={"event_id": str(event.event_id)})
            return
        await handler(session, event)


def _without_handler(event: Event, handlers: Handlers, log: Mapping[str, Any]) -> Outcome:
    """İşleyicisi olmayan olaya verilecek cevap."""
    if any(event_type == event.event_type for event_type, _ in handlers):
        # İki sürüm birlikte gönderilirken öbür sürümün kopyası işlenir.
        logger.warning("consumer.unsupported_version", extra=log)
        return Outcome.ACK
    logger.error("consumer.no_handler", extra=log)
    return Outcome.DEAD_LETTER


def _trace_carrier(headers: Mapping[str, Any]) -> dict[str, str]:
    """Mesajın başlıklarından yalnızca izi alır. Okunamayan iz yok sayılır."""
    value = headers.get("traceparent", "")
    if isinstance(value, bytes):
        value = value.decode("ascii", errors="replace")
    return {"traceparent": str(value)}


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
    işaretlenirse olay bırakılır (RELEASE). stop verilmezse veritabanı gelene kadar bekler.
    Log'a olayın içeriği (payload) yazılmaz, yalnızca kimliği ve türü yazılır.
    """
    try:
        event = Event.model_validate_json(body)
    except ValidationError as error:
        logger.error("consumer.invalid_event", extra={"errors": error.error_count()})
        return Outcome.DEAD_LETTER

    log = {
        "event_id": str(event.event_id),
        "event_type": event.event_type,
        "event_version": event.event_version,
    }
    handler = handlers.get((event.event_type, event.event_version))
    if handler is None:
        return _without_handler(event, handlers, log)

    stop = stop or asyncio.Event()
    delay = INFRA_RETRY_FIRST_SECONDS
    # İşleme adımı, yayınlayanın gönderim adımının altında açılır. İşleyicinin outbox'a
    # yazdığı yeni olay da bu adımın izini taşır.
    with tracer.start_as_current_span(
        f"{event.event_type} process",
        context=_propagator.extract(_trace_carrier(headers)),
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
            except PermanentEventError as error:
                logger.error(
                    "consumer.permanent_failure", extra={**log, "error": type(error).__name__}
                )
                return Outcome.DEAD_LETTER
            except TimeoutError:
                logger.error("consumer.handler_timeout", extra=log)
                return Outcome.RETRY
            except Exception as error:
                if not _is_infrastructure(error):
                    logger.error(
                        "consumer.handler_failed", extra={**log, "error": type(error).__name__}
                    )
                    return Outcome.RETRY
                logger.warning(
                    "consumer.database_unavailable",
                    extra={**log, "error": type(error).__name__, "retry_in_seconds": delay},
                )
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), delay)
                if stop.is_set():
                    return Outcome.RELEASE
                delay = min(delay * 2, INFRA_RETRY_MAX_SECONDS)
            else:
                return Outcome.ACK


def _from_producer(message: AbstractIncomingMessage) -> bool:
    """Olayı, türünü yayınlayan servisin kullanıcısı mı göndermiş?

    RabbitMQ'nun izinleri mesajın etiketine (routing key) bakar, gövdedeki türe bakmaz. Bu
    denetim olmasaydı model kendi etiketiyle, içinde user.deleted yazan bir olay gönderebilirdi.
    user_id'yi gönderen yazar, ama RabbitMQ bağlanan kullanıcıdan farklı bir adı kabul etmez.
    """
    try:
        event = Event.model_validate_json(message.body)
    except ValidationError:
        return True  # Bozuk olayı process_event kendisi reddeder.
    expected = EVENT_PRODUCERS.get(event.event_type)
    if expected is not None and message.user_id == expected:
        return True
    logger.error(
        "consumer.wrong_sender",
        extra={
            "event_id": str(event.event_id),
            "event_type": event.event_type,
            "sender": message.user_id,
            "expected": expected,
        },
    )
    return False


async def _answer(message: AbstractIncomingMessage, outcome: Outcome) -> None:
    """process_event'in cevabını RabbitMQ'ya iletir.

    Cevap gidemezse (kanal kapandı, bağlantı koptu) yalnızca log'a yazılır. RabbitMQ
    onaylanmamış olayı tekrar verir. Olay işlendiyse tbl_processed_events onu yakalar.
    """
    try:
        if outcome is Outcome.ACK:
            await message.ack()
        elif outcome is Outcome.RETRY:
            # reject deneme sayısını artırır, nack artırmaz (RabbitMQ 4.3+).
            await message.reject(requeue=True)
        elif outcome is Outcome.RELEASE:
            await message.nack(requeue=True)
        else:
            await message.reject(requeue=False)
    except Exception as error:
        logger.warning(
            "consumer.answer_failed",
            extra={"outcome": outcome.value, "error": type(error).__name__},
        )


async def run_consumer(
    engine: AsyncEngine,
    table: Table,
    *,
    queue: str,
    url: str,
    handlers: Handlers,
    stop: asyncio.Event,
    prefetch: int = PREFETCH,
    shutdown_timeout: float = SHUTDOWN_TIMEOUT_SECONDS,
) -> None:
    """stop işaretlenene kadar kuyruğu dinler. Servisin worker süreci bunu çalıştırır.

    Aynı anda en fazla prefetch kadar olay işlenir. Her olay veritabanı havuzundan bir
    bağlantı tutar. Havuz varsayılan olarak 15 bağlantı verir (db.create_engine), bu yüzden
    prefetch ondan küçük kalmalıdır. Olayların sırası garanti değildir.

    stop işaretlenince yeni olay alınmaz, işlenmekte olanlar shutdown_timeout kadar
    beklenir. Bitmeyenler kesilir ve deneme hakkı yemeden kuyruğa bırakılır.
    """
    in_flight: set[asyncio.Task[Any]] = set()

    async def on_message(message: AbstractIncomingMessage) -> None:
        current = asyncio.current_task()
        if current is not None:
            in_flight.add(current)
        try:
            if _from_producer(message):
                outcome = await process_event(
                    engine, table, message.body, message.headers, handlers, stop=stop
                )
            else:
                outcome = Outcome.DEAD_LETTER
        except asyncio.CancelledError:
            # Kapanış süresi doldu. Olay bırakılır, deneme hakkı yemez. Kanal onaylanmamış
            # olayla kapansaydı RabbitMQ bunu başarısız deneme sayardı.
            await _answer(message, Outcome.RELEASE)
            raise
        except Exception as error:
            # Cevapsız kalan olay prefetch'te yer tutar, birkaç tanesi servisi durdurur.
            logger.error(
                "consumer.unexpected_error",
                extra={"message_id": message.message_id, "error": type(error).__name__},
            )
            await _answer(message, Outcome.RETRY)
        else:
            await _answer(message, outcome)
        finally:
            in_flight.discard(current)

    connection = await aio_pika.connect_robust(url)
    async with connection:
        channel = await connection.channel()
        await channel.set_qos(prefetch_count=prefetch)
        source = await channel.get_queue(queue, ensure=True)
        tag = await source.consume(on_message)
        logger.info("consumer.started", extra={"queue": queue})

        await stop.wait()
        await source.cancel(tag)
        if in_flight:
            _, pending = await asyncio.wait(set(in_flight), timeout=shutdown_timeout)
            for task in pending:
                task.cancel()
            if pending:
                logger.warning("consumer.shutdown_cancelled", extra={"count": len(pending)})
                await asyncio.wait(pending)
    logger.info("consumer.stopped", extra={"queue": queue})
