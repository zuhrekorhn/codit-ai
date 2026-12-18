"""Outbox yazıcı: yayınlanacak olayı iş verisiyle aynı transaction'da tbl_outbox'a yazar.

Outbox bir "giden kutusu" tablosudur. Servis bir işi kaydederken o işin haberini (olayı)
aynı transaction'da bu tabloya yazar. Ya ikisi birden kaydedilir ya da hiçbiri. Böylece
"iş kaydedildi ama haber kayboldu" durumu yaşanmaz. Olayı tablodan alıp RabbitMQ'ya
taşıyan ayrı süreç (relay) #42'nin işidir.

Kullanım:

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    outbox = outbox_table(metadata)                  # servisin tables.py dosyasında

    async with session.begin():
        ...                                          # iş verisini yaz
        await write_event(session, outbox, event_type="message.completed",
                          event_version=1, payload={...})

Zarfın diğer alanları tabloda yoktur: occurred_at = created_at, producer servisin
adıdır, trace_id de traceparent'ın içinden çıkarılır (contracts/events/README.md).
"""

import json
import re
import uuid
from collections.abc import Mapping
from datetime import timedelta
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.trace.id_generator import RandomIdGenerator
from opentelemetry.trace import SpanContext, TraceFlags
from sqlalchemy import Column, DateTime, Index, Integer, MetaData, Table, Text, func, insert, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

# Zarftaki event_type kuralıyla aynı (contracts/events/envelope.schema.json).
_EVENT_TYPE = re.compile(r"^[a-z]+\.[a-z_]+$")

_tracer = trace.get_tracer(__name__)


def outbox_table(metadata: MetaData) -> Table:
    """tbl_outbox tablosunu servisin kendi metadata'sına ekler.

    Tablo her servisin kendi veritabanında durur, tanımı ise tek yerdedir.
    Sütunların açıklaması services/chat/SCHEMA.md dosyasında.
    """
    return Table(
        "tbl_outbox",
        metadata,
        Column("id", UUID(as_uuid=True), primary_key=True),
        Column("event_type", Text, nullable=False),
        Column("event_version", Integer, nullable=False),
        Column("payload", JSONB, nullable=False),
        Column("traceparent", Text, nullable=False),
        # now(): transaction'ın başladığı an. İş verisinin zamanıyla aynıdır.
        Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
        Column("published_at", DateTime(timezone=True), nullable=True),
        # Gidemeyen olay bir süre bekletilir, bu sürede turda yer tutmaz (outbox_relay.py).
        Column("attempts", Integer, nullable=False, server_default=text("0")),
        Column(
            "next_attempt_at", DateTime(timezone=True), nullable=False, server_default=func.now()
        ),
        # Gönderen süreç yalnızca henüz gönderilmemiş satırlara bakar. Gönderilmiş satırlar
        # biriktikçe index büyümesin diye yalnızca onları kapsar.
        Index(
            "ix_tbl_outbox_unpublished",
            "next_attempt_at",
            postgresql_where=Column("published_at").is_(None),
        ),
    )


def _traceparent(context: SpanContext) -> str:
    return f"00-{context.trace_id:032x}-{context.span_id:016x}-{int(context.trace_flags):02x}"


def _random_context() -> SpanContext:
    """İzleme hiç kurulmamışsa (ör. bir betikte) kullanılan, rastgele bir iz kimliği."""
    ids = RandomIdGenerator()
    return SpanContext(
        trace_id=ids.generate_trace_id(),
        span_id=ids.generate_span_id(),
        is_remote=False,
        trace_flags=TraceFlags(TraceFlags.SAMPLED),
    )


async def write_event(
    session: AsyncSession,
    table: Table,
    *,
    event_type: str,
    event_version: int,
    payload: Mapping[str, Any],
    hold: timedelta = timedelta(0),
    tracer: trace.Tracer = _tracer,
) -> uuid.UUID:
    """Olayı çağıranın transaction'ına yazar ve olayın kimliğini (event_id) döner.

    Commit etmez. Commit'i iş verisini yazan kod yapar, olay da onunla birlikte kaydedilir.
    Payload JSON'a hazır olmalıdır: UUID ve tarih gibi değerler önce yazıya çevrilir.
    hold verilirse relay olayı o süre dolana kadar göndermez. Servis bu arada eksik bir bilgiyi
    tamamlayıp olayı erken bırakabilir. occurred_at yine olayın yazıldığı andır.
    İstek içinde çağrılırsa olay isteğin izini taşır. İz yoksa (arka plandaki bir iş)
    olay için kısa bir "outbox.write" adımı açılır, böylece bu iz de Grafana'da görünür.
    """
    if not _EVENT_TYPE.match(event_type):
        raise ValueError(f"event_type <konu>.<fiil> biçiminde olmalı, gelen: {event_type!r}")
    if event_version < 1:
        raise ValueError(f"event_version en az 1 olmalı, gelen: {event_version}")
    try:
        json.dumps(payload)
    except TypeError as error:
        raise TypeError(f"payload JSON'a çevrilemiyor: {error}") from error

    current = trace.get_current_span().get_span_context()
    if current.is_valid:
        return await _insert(session, table, event_type, event_version, payload, hold, current)
    with tracer.start_as_current_span("outbox.write") as span:
        context = span.get_span_context()
        if not context.is_valid:
            context = _random_context()
        return await _insert(session, table, event_type, event_version, payload, hold, context)


async def _insert(
    session: AsyncSession,
    table: Table,
    event_type: str,
    event_version: int,
    payload: Mapping[str, Any],
    hold: timedelta,
    context: SpanContext,
) -> uuid.UUID:
    event_id = uuid.uuid4()
    await session.execute(
        insert(table).values(
            id=event_id,
            event_type=event_type,
            event_version=event_version,
            payload=dict(payload),
            traceparent=_traceparent(context),
            next_attempt_at=func.now() + hold,
        )
    )
    return event_id
