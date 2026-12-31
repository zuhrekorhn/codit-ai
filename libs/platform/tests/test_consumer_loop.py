"""Olay tüketicisinin döngüsü: kuyruğu dinler, cevabı RabbitMQ'ya verir, düzgün kapanır.

Testler gerçek PostgreSQL ve RabbitMQ'da çalışır. Gerçek kuyruklara dokunmamak için her
test kendi geçici quorum kuyruğunu, ölü mektup exchange'ini ve kuyruğunu açar. Deneme
sınırı ve denemeler arasındaki bekleme gerçek düzenden okunur
(infra/rabbitmq/definitions.json) ve kuyruğa argüman olarak verilir. Testler uzun sürmesin
diye beklemeler 100 kat kısaltılır.
"""

import asyncio
import itertools
import json
import secrets
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import aio_pika
import pytest
from aio_pika.abc import AbstractChannel, AbstractIncomingMessage, AbstractQueue
from aio_pika.exceptions import DeliveryError
from codit_platform.consumer import (
    EVENT_PRODUCERS,
    Event,
    processed_events_table,
    run_consumer,
)
from codit_platform.db import NAMING_CONVENTION, create_engine
from sqlalchemy import MetaData, func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parents[3]
EXAMPLE = json.loads(
    (ROOT / "contracts" / "events" / "examples" / "user.deleted.v1" / "valid.json").read_text(
        encoding="utf-8"
    )
)

# Gerçek düzende ilk bekleme 15 saniye, testte 0,15 saniye.
DELAY_DIVISOR = 100
FIRST_DELAY_SECONDS = 0.15

metadata = MetaData(naming_convention=NAMING_CONVENTION)
processed = processed_events_table(metadata)


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture(autouse=True)
def _sender(test_sender: str) -> None:
    """Olaylar codit kullanıcısıyla gönderilir, bu dosyada her türün yayınlayanı odur."""


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


@dataclass
class Broker:
    channel: AbstractChannel
    queue: AbstractQueue
    dead: AbstractQueue


def _retry_arguments() -> dict[str, Any]:
    """usage.events kuyruğunun policy'si, kuyruk argümanı olarak ve kısa beklemelerle."""
    definitions = json.loads(
        (ROOT / "infra" / "rabbitmq" / "definitions.json").read_text(encoding="utf-8")
    )
    (policy,) = (p for p in definitions["policies"] if p["name"] == "usage.events-dead-letter")
    delays = ("delayed-retry-min", "delayed-retry-max")
    return {
        f"x-{key}": value // DELAY_DIVISOR if key in delays else value
        for key, value in policy["definition"].items()
    }


@pytest.fixture
def extra_arguments() -> dict[str, Any]:
    """Testin kuyruğa eklediği argümanlar."""
    return {}


@pytest.fixture
async def broker(rabbitmq_url: str, extra_arguments: dict[str, Any]) -> AsyncIterator[Broker]:
    """Geçici bir quorum kuyruğu. 5. başarısız teslimden sonra olay dead kuyruğuna gider."""
    suffix = secrets.token_hex(4)
    connection = await aio_pika.connect_robust(rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        dlx = await channel.declare_exchange(f"test.dlx.{suffix}", aio_pika.ExchangeType.DIRECT)
        dead = await channel.declare_queue(f"test.events.{suffix}.dlq", exclusive=True)
        await dead.bind(dlx, routing_key="dead")
        queue = await channel.declare_queue(
            f"test.events.{suffix}",
            durable=True,
            arguments={
                **_retry_arguments(),
                "x-queue-type": "quorum",
                "x-dead-letter-exchange": dlx.name,
                "x-dead-letter-routing-key": "dead",
                **extra_arguments,
            },
        )
        yield Broker(channel, queue, dead)
        await queue.delete(if_unused=False, if_empty=False)
        await dlx.delete()


async def _publish(broker: Broker, body: bytes, sender: str | None = "codit") -> None:
    await broker.channel.default_exchange.publish(
        aio_pika.Message(body, delivery_mode=aio_pika.DeliveryMode.PERSISTENT, user_id=sender),
        routing_key=broker.queue.name,
    )


def _body() -> bytes:
    return json.dumps({**EXAMPLE, "event_id": str(uuid.uuid4())}).encode()


async def _get(queue: AbstractQueue, seconds: float = 10) -> AbstractIncomingMessage:
    """Kuyruğu dinler ve ilk gelen mesajı alır."""
    arrived: asyncio.Queue[AbstractIncomingMessage] = asyncio.Queue()
    tag = await queue.consume(arrived.put, no_ack=True)
    try:
        return await asyncio.wait_for(arrived.get(), seconds)
    finally:
        await queue.cancel(tag)


async def _publish_and_reject(broker: Broker, times: int) -> None:
    """Her olayı gönderir ve reddedilmesini bekler, sonra sıradakini gönderir."""
    rejected: asyncio.Queue[None] = asyncio.Queue()

    async def reject(message: AbstractIncomingMessage) -> None:
        await message.reject(requeue=False)
        await rejected.put(None)

    await broker.queue.consume(reject)
    for _ in range(times):
        await _publish(broker, _body())
        await asyncio.wait_for(rejected.get(), 10)


async def _count(engine: AsyncEngine) -> int:
    async with AsyncSession(engine) as session:
        return int(
            (await session.execute(select(func.count()).select_from(processed))).scalar_one()
        )


def _start(
    engine: AsyncEngine, broker: Broker, url: str, handler: Any, stop: asyncio.Event, **kw: Any
) -> asyncio.Task[None]:
    return asyncio.create_task(
        run_consumer(
            engine,
            processed,
            queue=broker.queue.name,
            url=url,
            handlers={("user.deleted", 1): handler},
            stop=stop,
            **kw,
        )
    )


async def test_olay_islenir_ve_onaylanir(
    engine: AsyncEngine, broker: Broker, rabbitmq_url: str
) -> None:
    done = asyncio.Event()

    async def handler(session: AsyncSession, event: Event) -> None:
        done.set()

    stop = asyncio.Event()
    task = _start(engine, broker, rabbitmq_url, handler, stop)
    await _publish(broker, _body())
    await asyncio.wait_for(done.wait(), 10)
    stop.set()
    await asyncio.wait_for(task, 10)

    assert await _count(engine) == 1
    assert await broker.queue.get(fail=False) is None


async def test_bes_kez_islenemeyen_olay_dlqya_duser(
    engine: AsyncEngine, broker: Broker, rabbitmq_url: str
) -> None:
    # delivery-limit 4: RabbitMQ ilk teslimi saymaz, her reject'i sayar. İşleyici tam
    # 5 kez çağrılır. nack sayılmasaydı olay sonsuza kadar dönerdi (RabbitMQ 4.3+).
    calls = 0

    async def failing(session: AsyncSession, event: Event) -> None:
        nonlocal calls
        calls += 1
        raise RuntimeError("işleyici düştü")

    stop = asyncio.Event()
    task = _start(engine, broker, rabbitmq_url, failing, stop)
    body = _body()
    await _publish(broker, body)
    dead = await _get(broker.dead)
    stop.set()
    await asyncio.wait_for(task, 10)

    assert dead.body == body
    assert calls == 5


async def test_denemeler_arasindaki_bekleme_artar(
    engine: AsyncEngine, broker: Broker, rabbitmq_url: str
) -> None:
    attempts: list[float] = []

    async def failing(session: AsyncSession, event: Event) -> None:
        attempts.append(time.monotonic())
        raise RuntimeError("işleyici düştü")

    stop = asyncio.Event()
    task = _start(engine, broker, rabbitmq_url, failing, stop)
    await _publish(broker, _body())
    await _get(broker.dead)
    stop.set()
    await asyncio.wait_for(task, 10)

    waits = [later - earlier for earlier, later in itertools.pairwise(attempts)]
    # Bekleme her denemede ilk bekleme kadar uzar. Ölçüm payı olarak yüzde 10 bırakıyorum.
    expected = [FIRST_DELAY_SECONDS * n * 0.9 for n in (1, 2, 3, 4)]
    assert len(waits) == len(expected)
    assert all(wait >= least for wait, least in zip(waits, expected, strict=True)), waits


async def test_bekleyen_olay_digerlerini_durdurmaz(
    engine: AsyncEngine, broker: Broker, rabbitmq_url: str
) -> None:
    # Tüketici aynı anda tek olay alıyor. Hatalı olay servisin elinde bekleseydi sağlam
    # olay ancak o bitince gelirdi.
    bad, good = _body(), _body()
    bad_id, good_id = (json.loads(body)["event_id"] for body in (bad, good))
    seen: list[str] = []
    retried = asyncio.Event()

    async def handler(session: AsyncSession, event: Event) -> None:
        seen.append(str(event.event_id))
        if seen.count(bad_id) == 2:
            retried.set()
        elif seen[-1] == bad_id:
            raise RuntimeError("ilk denemede düştü")

    await _publish(broker, bad)
    await _publish(broker, good)
    stop = asyncio.Event()
    task = _start(engine, broker, rabbitmq_url, handler, stop, prefetch=1)
    await asyncio.wait_for(retried.wait(), 10)
    stop.set()
    await asyncio.wait_for(task, 10)

    assert seen == [bad_id, good_id, bad_id]


async def test_kapanis_bekleyen_olayin_hakkini_yemez(
    engine: AsyncEngine, broker: Broker, rabbitmq_url: str
) -> None:
    failed = asyncio.Event()

    async def failing(session: AsyncSession, event: Event) -> None:
        failed.set()
        raise RuntimeError("işleyici düştü")

    stop = asyncio.Event()
    task = _start(engine, broker, rabbitmq_url, failing, stop)
    body = _body()
    await _publish(broker, body)
    await asyncio.wait_for(failed.wait(), 10)
    # Olay geri konur ve RabbitMQ'da ikinci denemesini beklerken servis kapanır.
    stop.set()
    await asyncio.wait_for(task, 10)

    returned = await _get(broker.queue)
    assert returned.body == body
    assert returned.headers["x-delivery-count"] == 1


async def test_bozuk_olay_beklemeden_dlqya_duser(
    engine: AsyncEngine, broker: Broker, rabbitmq_url: str
) -> None:
    calls = 0

    async def handler(session: AsyncSession, event: Event) -> None:
        nonlocal calls
        calls += 1

    stop = asyncio.Event()
    task = _start(engine, broker, rabbitmq_url, handler, stop)
    await _publish(broker, b"{bozuk")
    dead = await _get(broker.dead)
    stop.set()
    await asyncio.wait_for(task, 10)

    assert dead.body == b"{bozuk"
    assert dead.headers["x-first-death-reason"] == "rejected"
    assert calls == 0


@pytest.mark.parametrize("sender", ["codit", None])
async def test_yayinlayani_olmayan_kullanicinin_olayi_islenmez(
    engine: AsyncEngine,
    broker: Broker,
    rabbitmq_url: str,
    monkeypatch: pytest.MonkeyPatch,
    sender: str | None,
) -> None:
    # Olayı codit gönderiyor, ama hesabın silindiğini yalnızca account söyleyebilir.
    # Gönderenin adı hiç yazılmamışsa da olay kabul edilmez.
    monkeypatch.setitem(EVENT_PRODUCERS, "user.deleted", "account")
    calls = 0

    async def handler(session: AsyncSession, event: Event) -> None:
        nonlocal calls
        calls += 1

    stop = asyncio.Event()
    task = _start(engine, broker, rabbitmq_url, handler, stop)
    body = _body()
    await _publish(broker, body, sender)
    dead = await _get(broker.dead)
    stop.set()
    await asyncio.wait_for(task, 10)

    assert dead.body == body
    assert calls == 0
    # Kimlik kaydedilseydi account'un aynı kimlikli gerçek olayı atlanırdı.
    assert await _count(engine) == 0


async def test_beklenmeyen_hatada_da_olay_cevapsiz_kalmaz(
    engine: AsyncEngine, broker: Broker, rabbitmq_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Cevapsız kalan olay prefetch'te yer tutar. 10 tanesi servisi durdurmaya yeterdi.
    async def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError("öngörmediğim bir hata")

    monkeypatch.setattr("codit_platform.consumer.process_event", broken)

    async def handler(session: AsyncSession, event: Event) -> None: ...

    stop = asyncio.Event()
    task = _start(engine, broker, rabbitmq_url, handler, stop)
    body = _body()
    await _publish(broker, body)
    dead = await _get(broker.dead)
    stop.set()
    await asyncio.wait_for(task, 10)

    assert dead.body == body


@pytest.mark.parametrize("extra_arguments", [{"x-max-length": 1}])
async def test_dlq_olayi_alamazsa_olay_kaybolmaz(broker: Broker) -> None:
    # Ölü mektup kuyruğunun bağlantısını koparıyorum, taşınan olayın gidecek yeri kalmıyor.
    # Tutulan olay kuyruğun sınırına sayılır ve bir süre sonra RabbitMQ yeni olayı geri çevirir.
    # Olay taşırken kaybolsaydı kuyruk hep boş kalır, bütün olaylar kabul edilirdi.
    # Bağlantı geri gelince olayın ulaştığını elle denedim, RabbitMQ 3 dakikada bir denediği
    # için teste koymadım (contracts/events/README.md, "İşlenemeyen olaylar").
    await broker.dead.unbind(f"test.dlx.{broker.queue.name.removeprefix('test.events.')}", "dead")

    with pytest.raises(DeliveryError):
        await _publish_and_reject(broker, times=10)


async def test_kapanista_islenen_olay_bitirilir(
    engine: AsyncEngine, broker: Broker, rabbitmq_url: str
) -> None:
    started = asyncio.Event()

    async def slow(session: AsyncSession, event: Event) -> None:
        started.set()
        await asyncio.sleep(0.5)

    stop = asyncio.Event()
    task = _start(engine, broker, rabbitmq_url, slow, stop)
    await _publish(broker, _body())
    await asyncio.wait_for(started.wait(), 10)
    stop.set()
    await asyncio.wait_for(task, 10)

    assert await _count(engine) == 1
    assert await broker.queue.get(fail=False) is None


async def test_kapanis_suresi_dolarsa_olay_kuyruga_doner(
    engine: AsyncEngine, broker: Broker, rabbitmq_url: str
) -> None:
    started = asyncio.Event()

    async def stuck(session: AsyncSession, event: Event) -> None:
        started.set()
        await asyncio.sleep(60)

    stop = asyncio.Event()
    task = _start(engine, broker, rabbitmq_url, stuck, stop, shutdown_timeout=0.3)
    body = _body()
    await _publish(broker, body)
    await asyncio.wait_for(started.wait(), 10)
    stop.set()
    await asyncio.wait_for(task, 10)

    # Olay deneme hakkı yemeden geri döner. Kanal onaylanmamış olayla kapansaydı
    # RabbitMQ bunu başarısız deneme sayar ve x-delivery-count 1 olurdu.
    returned = await _get(broker.queue)
    assert returned.body == body
    assert returned.headers.get("x-delivery-count", 0) == 0
    assert await _count(engine) == 0
