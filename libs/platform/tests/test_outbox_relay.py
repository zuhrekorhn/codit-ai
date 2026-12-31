"""Outbox relay: giden kutusundaki olayları RabbitMQ'ya taşır.

Testler gerçek PostgreSQL ve RabbitMQ'da çalışır. Gerçek codit.events'e dokunmamak için
her test kendi geçici exchange'ini ve kuyruğunu açar. Kuyruk yalnızca message.completed
olayına bağlıdır, user.deleted hiçbir kuyruğa gitmez.
"""

import asyncio
import json
import secrets
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, cast

import aio_pika
import pytest
from aio_pika.abc import (
    AbstractChannel,
    AbstractExchange,
    AbstractIncomingMessage,
    AbstractQueue,
)
from codit_platform.db import NAMING_CONVENTION, create_engine
from codit_platform.outbox import outbox_table, write_event
from codit_platform.outbox_relay import BATCH_SIZE, RelayStuckError, relay_once, run_relay
from jsonschema import Draft202012Validator
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy import MetaData, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

pytestmark = pytest.mark.anyio

ENVELOPE = json.loads(
    (
        Path(__file__).resolve().parents[3] / "contracts" / "events" / "envelope.schema.json"
    ).read_text(encoding="utf-8")
)

metadata = MetaData(naming_convention=NAMING_CONVENTION)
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


@pytest.fixture
async def broker(rabbitmq_url: str) -> AsyncIterator[tuple[AbstractExchange, AbstractQueue]]:
    """Geçici bir exchange ve ona message.completed ile bağlı geçici bir kuyruk."""
    connection = await aio_pika.connect_robust(rabbitmq_url)
    async with connection:
        channel = await connection.channel(on_return_raises=True)
        exchange = await channel.declare_exchange(
            f"test.events.{secrets.token_hex(4)}", aio_pika.ExchangeType.TOPIC, auto_delete=True
        )
        queue = await channel.declare_queue(exclusive=True)
        await queue.bind(exchange, routing_key="message.completed")
        yield exchange, queue
        await exchange.delete()


async def _write(engine: AsyncEngine, event_type: str = "message.completed") -> str:
    async with AsyncSession(engine) as session, session.begin():
        event_id = await write_event(
            session, outbox, event_type=event_type, event_version=1, payload={"seq": 3}
        )
    return str(event_id)


async def _received(queue: AbstractQueue) -> list[AbstractIncomingMessage]:
    messages = []
    while (message := await queue.get(no_ack=True, fail=False, timeout=5)) is not None:
        messages.append(message)
    return messages


async def _first_message(queue: AbstractQueue, seconds: float = 10) -> AbstractIncomingMessage:
    """Kuyruğu dinler ve ilk gelen mesajı döner."""
    arrived: asyncio.Queue[AbstractIncomingMessage] = asyncio.Queue()
    tag = await queue.consume(arrived.put, no_ack=True)
    try:
        return await asyncio.wait_for(arrived.get(), seconds)
    finally:
        await queue.cancel(tag)


async def _traceparent(engine: AsyncEngine) -> str:
    async with AsyncSession(engine) as session:
        return str((await session.execute(select(outbox.c.traceparent))).scalar_one())


async def _published(engine: AsyncEngine, event_id: str) -> bool:
    async with AsyncSession(engine) as session:
        row = (await session.execute(select(outbox).where(outbox.c.id == event_id))).one()
    return row.published_at is not None


async def _make_due(engine: AsyncEngine, event_id: str) -> None:
    """Bekleme süresi dolmuş gibi yapar, test gerçekten beklemez."""
    async with engine.begin() as connection:
        await connection.execute(
            update(outbox).where(outbox.c.id == event_id).values(next_attempt_at=func.now())
        )


async def _seconds_until_next_attempt(engine: AsyncEngine, event_id: str) -> float:
    async with engine.connect() as connection:
        remaining = await connection.execute(
            select(outbox.c.next_attempt_at - func.now()).where(outbox.c.id == event_id)
        )
        return float(remaining.scalar_one().total_seconds())


async def test_olay_kuyruga_ulasir_ve_gonderildi_olarak_isaretlenir(
    engine: AsyncEngine, broker: tuple[AbstractExchange, AbstractQueue]
) -> None:
    exchange, queue = broker
    event_id = await _write(engine)

    sent = await relay_once(engine, outbox, exchange, producer="chat")

    (message,) = await _received(queue)
    assert sent == 1
    assert message.message_id == event_id
    assert message.routing_key == "message.completed"
    assert message.content_type == "application/json"
    assert message.delivery_mode == aio_pika.DeliveryMode.PERSISTENT
    assert await _published(engine, event_id)


async def test_zarf_sozlesmeye_uyar(
    engine: AsyncEngine, broker: tuple[AbstractExchange, AbstractQueue]
) -> None:
    exchange, queue = broker
    event_id = await _write(engine)

    await relay_once(engine, outbox, exchange, producer="chat")

    (message,) = await _received(queue)
    envelope = json.loads(message.body)
    validator = Draft202012Validator(ENVELOPE, format_checker=Draft202012Validator.FORMAT_CHECKER)
    assert list(validator.iter_errors(envelope)) == []
    assert envelope["event_id"] == event_id
    assert envelope["event_type"] == "message.completed"
    assert envelope["event_version"] == 1
    assert envelope["producer"] == "chat"
    assert envelope["payload"] == {"seq": 3}
    assert envelope["trace_id"] == (await _traceparent(engine)).split("-")[1]


async def test_mesajin_traceparent_basligi_gonderim_adimini_gosterir(
    engine: AsyncEngine, broker: tuple[AbstractExchange, AbstractQueue]
) -> None:
    # Dinleyen servis izi bu başlıktan sürdürür. Başlık olayı yazan isteğin izinde açılan
    # "publish" adımını gösterir. Grafana'da istek, gönderim ve işleme tek iz olur.
    exchange, queue = broker
    await _write(engine)
    provider = TracerProvider()
    spans = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(spans))

    await relay_once(engine, outbox, exchange, producer="chat", tracer=provider.get_tracer("test"))

    (message,) = await _received(queue)
    (span,) = spans.get_finished_spans()
    stored = await _traceparent(engine)
    header = str(message.headers["traceparent"])
    assert span.name == "message.completed publish"
    assert span.kind == trace.SpanKind.PRODUCER
    assert span.parent is not None
    assert f"{span.parent.span_id:016x}" == stored.split("-")[2]
    assert header.split("-")[1] == stored.split("-")[1]
    assert header.split("-")[2] == f"{span.context.span_id:016x}"


async def test_izleme_kurulmamissa_baslik_kutudaki_izi_tasir(
    engine: AsyncEngine, broker: tuple[AbstractExchange, AbstractQueue]
) -> None:
    exchange, queue = broker
    await _write(engine)

    await relay_once(engine, outbox, exchange, producer="chat", tracer=trace.NoOpTracer())

    (message,) = await _received(queue)
    assert message.headers["traceparent"] == await _traceparent(engine)


async def test_gonderilmis_olay_tekrar_gonderilmez(
    engine: AsyncEngine, broker: tuple[AbstractExchange, AbstractQueue]
) -> None:
    exchange, queue = broker
    await _write(engine)

    await relay_once(engine, outbox, exchange, producer="chat")
    sent_again = await relay_once(engine, outbox, exchange, producer="chat")

    assert sent_again == 0
    assert len(await _received(queue)) == 1


async def test_hicbir_kuyruga_gitmeyen_olay_kutuda_kalir_digerleri_gider(
    engine: AsyncEngine, broker: tuple[AbstractExchange, AbstractQueue]
) -> None:
    # RabbitMQ bağlı kuyruğu olmayan olayı sessizce siler. Relay olayı mandatory
    # gönderir, RabbitMQ geri çevirir, olay kutuda kalır. Düzen düzelince gider.
    exchange, queue = broker
    lost = await _write(engine, event_type="user.deleted")
    delivered = await _write(engine)

    # Her turda tek tür gider, bu yüzden iki tur gerekir.
    first = await relay_once(engine, outbox, exchange, producer="chat")
    second = await relay_once(engine, outbox, exchange, producer="chat")

    assert (first, second) == (0, 1)
    assert not await _published(engine, lost)
    assert await _published(engine, delivered)
    (message,) = await _received(queue)
    assert message.message_id == delivered


async def test_gidemeyen_olaylar_bir_turu_doldursa_da_yeni_olay_gider(
    engine: AsyncEngine, broker: tuple[AbstractExchange, AbstractQueue]
) -> None:
    # Relay her turda en eski olayları alır. Gidemeyenler hep en önde kalsaydı turu
    # doldurur ve arkalarındaki olaya sıra hiç gelmezdi.
    exchange, _ = broker
    for _ in range(BATCH_SIZE):
        await _write(engine, event_type="user.deleted")
    waiting = await _write(engine)

    await relay_once(engine, outbox, exchange, producer="chat")
    await relay_once(engine, outbox, exchange, producer="chat")

    assert await _published(engine, waiting)


class _RefusingExchange:
    """user.deleted'ı reddedip kanalı kapatan RabbitMQ.

    Servisin yetkisi olmayan bir olayda RabbitMQ kanalı kapatır, o sırada yolda olan bütün
    olaylar düşer. Olmayan bir exchange'e göndermek de kanalı aynı şekilde kapatır. Bunu
    kullanıyorum, çünkü test yönetici kullanıcısıyla bağlanıyor ve ona her şey serbest.
    """

    def __init__(self, channel: AbstractChannel, allowed: AbstractExchange) -> None:
        self._channel = channel
        self._allowed = allowed
        self.name = allowed.name

    async def publish(self, message: aio_pika.Message, routing_key: str, **kwargs: Any) -> Any:
        target = self._allowed
        if routing_key == "user.deleted":
            target = await self._channel.get_exchange(f"{self.name}.yok", ensure=False)
        return await target.publish(message, routing_key, **kwargs)


async def test_reddedilen_olay_turu_digerlerini_durdurmaz(
    engine: AsyncEngine, broker: tuple[AbstractExchange, AbstractQueue], rabbitmq_url: str
) -> None:
    # Türler aynı turda gitseydi hepsi birlikte düşer, aynı süre bekler ve yine aynı turda
    # denenirdi. Reddedilenden önce gönderilenler de her turda kuyruğa yeniden girerdi.
    exchange, queue = broker
    allowed = [await _write(engine) for _ in range(5)]
    refused = await _write(engine, event_type="user.deleted")
    allowed += [await _write(engine) for _ in range(5)]
    await _make_due(engine, refused)
    for event_id in allowed:
        await _make_due(engine, event_id)

    connection = await aio_pika.connect_robust(rabbitmq_url)
    async with connection:
        channel = await connection.channel(on_return_raises=True)
        refusing = _RefusingExchange(channel, await channel.get_exchange(exchange.name))
        async with asyncio.timeout(15):
            while not all([await _published(engine, event_id) for event_id in allowed]):
                await relay_once(engine, outbox, cast(AbstractExchange, refusing), producer="chat")
                await asyncio.sleep(0.1)

    assert not await _published(engine, refused)
    assert sorted(str(m.message_id) for m in await _received(queue)) == sorted(allowed)


async def test_gidemeyen_olay_bekler_ve_duzen_duzelince_gider(
    engine: AsyncEngine, broker: tuple[AbstractExchange, AbstractQueue]
) -> None:
    exchange, queue = broker
    event_id = await _write(engine, event_type="user.deleted")
    await relay_once(engine, outbox, exchange, producer="chat")
    await queue.bind(exchange, routing_key="user.deleted")

    too_early = await relay_once(engine, outbox, exchange, producer="chat")
    await _make_due(engine, event_id)
    on_time = await relay_once(engine, outbox, exchange, producer="chat")

    assert (too_early, on_time) == (0, 1)
    (message,) = await _received(queue)
    assert message.message_id == event_id


async def test_bekleme_her_denemede_uzar_ama_bir_dakikayi_asmaz(
    engine: AsyncEngine, broker: tuple[AbstractExchange, AbstractQueue]
) -> None:
    # RabbitMQ uzun süre kapalı kalabilir. Relay hiçbir olaydan vazgeçmez, yalnızca seyrek dener.
    exchange, _ = broker
    event_id = await _write(engine, event_type="user.deleted")

    waits = []
    for _ in range(8):
        await _make_due(engine, event_id)
        await relay_once(engine, outbox, exchange, producer="chat")
        waits.append(await _seconds_until_next_attempt(engine, event_id))

    assert waits == pytest.approx([1, 2, 4, 8, 16, 32, 60, 60], abs=0.9)


async def test_iki_relay_ayni_anda_calisinca_her_olay_bir_kez_gider(
    engine: AsyncEngine, broker: tuple[AbstractExchange, AbstractQueue]
) -> None:
    # SKIP LOCKED: bir relay'in kilitlediği satırları öbürü atlar.
    exchange, queue = broker
    for _ in range(20):
        await _write(engine)

    first, second = await asyncio.gather(
        relay_once(engine, outbox, exchange, producer="chat"),
        relay_once(engine, outbox, exchange, producer="chat"),
    )

    messages = await _received(queue)
    assert first + second == 20
    assert len({m.message_id for m in messages}) == len(messages) == 20


async def test_run_relay_olaylari_gonderir_ve_istenince_durur(
    engine: AsyncEngine, broker: tuple[AbstractExchange, AbstractQueue], rabbitmq_url: str
) -> None:
    exchange, queue = broker
    event_id = await _write(engine)
    stop = asyncio.Event()

    task = asyncio.create_task(
        run_relay(
            engine, outbox, producer="chat", url=rabbitmq_url, exchange=exchange.name, stop=stop
        )
    )
    message = await _first_message(queue)
    stop.set()
    await asyncio.wait_for(task, timeout=10)

    assert message.message_id == event_id
    # Dinleyen servis göndereni bu addan tanır. RabbitMQ başka bir adı kabul etmez.
    assert message.user_id == "codit"


async def test_takilan_tur_sureci_durdurur(
    engine: AsyncEngine,
    broker: tuple[AbstractExchange, AbstractQueue],
    rabbitmq_url: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Takılan relay kendini kapatır, Docker onu yeniden başlatır (restart: unless-stopped).
    exchange, _ = broker

    async def stuck(*args: Any, **kwargs: Any) -> int:
        await asyncio.sleep(60)
        return 0

    monkeypatch.setattr("codit_platform.outbox_relay.relay_once", stuck)

    relay = run_relay(
        engine,
        outbox,
        producer="chat",
        url=rabbitmq_url,
        exchange=exchange.name,
        stop=asyncio.Event(),
        turn_timeout=0.2,
    )

    # Dış sınır: relay kendini kapatmazsa test asılı kalmasın, TimeoutError ile düşsün.
    with pytest.raises(RelayStuckError):
        await asyncio.wait_for(relay, timeout=5)
