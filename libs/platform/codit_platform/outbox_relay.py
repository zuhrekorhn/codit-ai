"""Outbox relay: giden kutusundaki (tbl_outbox) olayları RabbitMQ'ya taşır.

Her turda gönderilmemiş satırlar kilitlenir (FOR UPDATE SKIP LOCKED), olaylar codit.events
exchange'ine gönderilir ve RabbitMQ'nun onayı (publisher confirm) beklenir. Yalnızca
onaylanan satırlar gönderildi olarak işaretlenir, sonra commit edilir.

Teslim "en az bir kez"dir. Relay gönderdikten sonra ama commit'ten önce çökerse olay
ikinci kez gider. Dinleyen servisler tekrar gelen olayı event_id ile tanır (#43).

Olayların sırası garanti değildir (contracts/events/README.md).
"""

import asyncio
import contextlib
import json
import logging
from datetime import UTC, datetime
from typing import Any, Literal

import aio_pika
from aio_pika.abc import AbstractExchange
from opentelemetry import trace
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from sqlalchemy import Row, Table, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

logger = logging.getLogger(__name__)
_tracer = trace.get_tracer(__name__)
_propagator = TraceContextTextMapPropagator()

Producer = Literal["account", "chat", "model", "billing", "usage", "media-jobs"]

EXCHANGE = "codit.events"
# Bir turda en fazla bu kadar olay gönderilir. Satırlar tur boyunca kilitli kalır.
BATCH_SIZE = 100
# RabbitMQ'nun onayı en fazla bu kadar beklenir. Süre dolarsa olay kutuda kalır.
CONFIRM_TIMEOUT_SECONDS = 10.0
# Bir tur bu süreyi aşarsa relay takılmış sayılır ve süreç kendini kapatır.
TURN_TIMEOUT_SECONDS = 30.0
# Kutu boşken ya da bir olay gidemediğinde sonraki tura kadar beklenir.
IDLE_SECONDS = 0.5


class RelayStuckError(RuntimeError):
    """Bir tur süre sınırını aştı. Süreç kapanır, Docker onu yeniden başlatır."""


def _envelope(row: Row[Any], producer: Producer) -> dict[str, Any]:
    """Satırdan olay zarfını kurar (contracts/events/envelope.schema.json)."""
    return {
        "event_id": str(row.id),
        "event_type": row.event_type,
        "event_version": row.event_version,
        "occurred_at": row.created_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        "producer": producer,
        # traceparent: 00-<trace_id>-<span_id>-<bayraklar>
        "trace_id": row.traceparent.split("-")[1],
        "payload": row.payload,
    }


async def _publish(
    exchange: AbstractExchange, row: Row[Any], producer: Producer, tracer: trace.Tracer
) -> None:
    # Gönderim adımı, olayı yazan isteğin izinin devamıdır. Mesajın traceparent
    # başlığı bu adımı gösterir, dinleyen servis izi oradan sürdürür.
    parent = _propagator.extract({"traceparent": row.traceparent})
    with tracer.start_as_current_span(
        f"{row.event_type} publish",
        context=parent,
        kind=trace.SpanKind.PRODUCER,
        attributes={
            "messaging.system": "rabbitmq",
            "messaging.operation.type": "send",
            "messaging.destination.name": exchange.name,
            "messaging.rabbitmq.destination.routing_key": row.event_type,
            "messaging.message.id": str(row.id),
        },
    ):
        headers: dict[str, str] = {}
        _propagator.inject(headers)
        message = aio_pika.Message(
            json.dumps(_envelope(row, producer), ensure_ascii=False).encode(),
            content_type="application/json",
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            message_id=str(row.id),
            type=row.event_type,
            app_id=producer,
            timestamp=row.created_at,
            # İzleme kurulmamışsa gönderim adımı geçersizdir, kutudaki iz aynen gider.
            headers={"traceparent": headers.get("traceparent", row.traceparent)},
        )
        await exchange.publish(
            message, routing_key=row.event_type, mandatory=True, timeout=CONFIRM_TIMEOUT_SECONDS
        )


async def relay_once(
    engine: AsyncEngine,
    table: Table,
    exchange: AbstractExchange,
    *,
    producer: Producer,
    tracer: trace.Tracer = _tracer,
) -> int:
    """Tek bir tur: bekleyen olayları gönderir ve gönderilen olay sayısını döner.

    Gidemeyen bir olay (RabbitMQ geri çevirdi, onay gelmedi) kutuda kalır ve sonraki
    turda yeniden denenir. Diğer olayları durdurmaz.

    Exchange'in kanalı on_return_raises=True ile açılmış olmalı. Yoksa RabbitMQ'nun
    geri çevirdiği (hiçbir kuyruğa gitmeyen) olay hata sayılmaz ve kaybolur.
    """
    async with AsyncSession(engine) as session, session.begin():
        rows = (
            await session.execute(
                select(table)
                .where(table.c.published_at.is_(None))
                .order_by(table.c.created_at)
                .limit(BATCH_SIZE)
                .with_for_update(skip_locked=True)
            )
        ).all()
        if not rows:
            return 0

        results = await asyncio.gather(
            *(_publish(exchange, row, producer, tracer) for row in rows),
            return_exceptions=True,
        )
        sent = []
        for row, result in zip(rows, results, strict=True):
            if isinstance(result, BaseException):
                logger.error(
                    "outbox.publish_failed",
                    extra={
                        "event_id": str(row.id),
                        "event_type": row.event_type,
                        "error": type(result).__name__,
                    },
                )
            else:
                sent.append(row.id)

        if sent:
            await session.execute(
                update(table).where(table.c.id.in_(sent)).values(published_at=datetime.now(UTC))
            )
    return len(sent)


async def run_relay(
    engine: AsyncEngine,
    table: Table,
    *,
    producer: Producer,
    url: str,
    stop: asyncio.Event,
    exchange: str = EXCHANGE,
    turn_timeout: float = TURN_TIMEOUT_SECONDS,
) -> None:
    """stop işaretlenene kadar turları sürdürür. Servisin worker süreci bunu çalıştırır.

    Veritabanı ya da RabbitMQ geçici olarak erişilemezse hata log'a yazılır ve bir sonraki
    turda yeniden denenir. RabbitMQ bağlantısı koparsa aio-pika kendisi yeniden bağlanır.
    Bir tur turn_timeout'u aşarsa RelayStuckError fırlatılır ve süreç kapanır.
    """
    connection = await aio_pika.connect_robust(url, timeout=CONFIRM_TIMEOUT_SECONDS)
    async with connection:
        # on_return_raises: hiçbir kuyruğa gitmeyen olay hata olur, sessizce kaybolmaz.
        channel = await connection.channel(on_return_raises=True)
        target = await channel.get_exchange(exchange, ensure=True)
        logger.info("outbox.relay_started", extra={"producer": producer})

        while not stop.is_set():
            try:
                sent = await asyncio.wait_for(
                    relay_once(engine, table, target, producer=producer), turn_timeout
                )
            except TimeoutError as error:
                logger.critical("outbox.relay_stuck", extra={"timeout_seconds": turn_timeout})
                raise RelayStuckError(f"Tur {turn_timeout} saniyeyi aştı") from error
            except Exception as error:
                logger.error("outbox.relay_failed", extra={"error": type(error).__name__})
                sent = 0

            # Tur doluysa kutuda bekleyen başka olay olabilir, beklemeden devam edilir.
            if sent < BATCH_SIZE:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), IDLE_SECONDS)
        logger.info("outbox.relay_stopped", extra={"producer": producer})
