"""model-worker: model'in olaylarını RabbitMQ'ya taşır ve gönderilmiş olayları siler.

Relay'in ve temizliğin kendisi libs/platform'da test ediliyor. Burada worker'ın doğru parçaları
birbirine bağladığına bakıyorum: model'in tablosu, model'in adı ve ayarlardaki adresler.
"""

import asyncio
import json
import secrets
import uuid
from collections.abc import AsyncIterator
from typing import Any

import aio_pika
import pytest
from aio_pika.abc import AbstractIncomingMessage, AbstractQueue
from codit_platform.db import create_engine
from codit_platform.outbox import write_event
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from model_service.adapters.tables import metadata, outbox
from model_service.config import ModelWorkerSettings
from model_service.worker import run

pytestmark = pytest.mark.anyio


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
def worker_settings(empty_database_url: str, rabbitmq_url: str) -> ModelWorkerSettings:
    return ModelWorkerSettings.model_validate(
        {
            "MODEL_DATABASE_URL": empty_database_url,
            "RABBITMQ_URL": rabbitmq_url,
            "LITELLM_URL": "http://127.0.0.1:1",
            "LITELLM_MODEL_KEY": "yok",
            "MODEL_REDIS_URL": "redis://127.0.0.1:1",
        }
    )


@pytest.fixture
async def broker(rabbitmq_url: str) -> AsyncIterator[tuple[str, AbstractQueue]]:
    """Geçici bir exchange ve ona model'in olaylarıyla bağlı geçici bir kuyruk."""
    connection = await aio_pika.connect_robust(rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        exchange = await channel.declare_exchange(
            f"test.events.{secrets.token_hex(4)}", aio_pika.ExchangeType.TOPIC, auto_delete=True
        )
        queue = await channel.declare_queue(exclusive=True)
        await queue.bind(exchange, routing_key="model.*")
        yield exchange.name, queue
        await exchange.delete()


@pytest.fixture
async def alive(rabbitmq_url: str) -> AsyncIterator[AbstractQueue]:
    """Worker'ın dinlediği geçici kuyruk. Çalışan worker'ın gerçek kuyruğuna dokunulmaz."""
    # connect_robust bildiği kuyruğu bellekten verir, dinleyen sayısı eski kalır.
    connection = await aio_pika.connect(rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        queue = await channel.declare_queue(f"test.alive.{secrets.token_hex(4)}", durable=True)
        yield queue
        await queue.delete(if_unused=False, if_empty=False)


async def _first_message(queue: AbstractQueue, seconds: float = 10) -> AbstractIncomingMessage:
    arrived: asyncio.Queue[AbstractIncomingMessage] = asyncio.Queue()
    tag = await queue.consume(arrived.put, no_ack=True)
    try:
        return await asyncio.wait_for(arrived.get(), seconds)
    finally:
        await queue.cancel(tag)


async def test_worker_olayi_model_adiyla_gonderir_ve_istenince_durur(
    engine: AsyncEngine,
    worker_settings: ModelWorkerSettings,
    broker: tuple[str, AbstractQueue],
    alive: AbstractQueue,
) -> None:
    exchange, queue = broker
    async with AsyncSession(engine) as session, session.begin():
        await write_event(
            session, outbox, event_type="model.tried", event_version=1, payload={"cost": 81_000}
        )
    stop = asyncio.Event()

    task = asyncio.create_task(
        run(worker_settings, stop, exchange=exchange, alive_queue=alive.name)
    )
    message = await _first_message(queue)
    seen = await alive.channel.declare_queue(alive.name, passive=True)
    stop.set()
    await asyncio.wait_for(task, timeout=10)

    assert seen.declaration_result.consumer_count == 1
    event = json.loads(message.body)
    assert message.routing_key == "model.tried"
    assert event["producer"] == "model"
    assert event["payload"] == {"cost": 81_000}


async def test_worker_gonderileli_yedi_gunu_gecen_olayi_siler(
    engine: AsyncEngine,
    worker_settings: ModelWorkerSettings,
    broker: tuple[str, AbstractQueue],
    alive: AbstractQueue,
) -> None:
    exchange, _ = broker
    old = await _sent_event(engine, "8 days")
    recent = await _sent_event(engine, "6 days")
    stop = asyncio.Event()

    task = asyncio.create_task(
        run(worker_settings, stop, exchange=exchange, alive_queue=alive.name)
    )
    left = await _events_without(engine, old)
    stop.set()
    await asyncio.wait_for(task, timeout=10)

    assert left == {recent}


async def _sent_event(engine: AsyncEngine, age: str) -> uuid.UUID:
    """age kadar önce gönderilmiş bir olay yazar."""
    async with AsyncSession(engine) as session, session.begin():
        event_id = await write_event(
            session, outbox, event_type="model.tried", event_version=1, payload={}
        )
        await session.execute(
            update(outbox)
            .where(outbox.c.id == event_id)
            .values(published_at=func.now() - text(f"interval '{age}'"))
        )
    return event_id


async def _events_without(engine: AsyncEngine, deleted: uuid.UUID) -> set[uuid.UUID]:
    """Bu olay silinene kadar bekler, tabloda kalan olayları döner."""
    left: set[uuid.UUID] = set()
    for _ in range(200):
        async with engine.connect() as connection:
            left = set((await connection.execute(select(outbox.c.id))).scalars())
        if deleted not in left:
            break
        await asyncio.sleep(0.05)
    return left
