"""usage-worker: kuyruktaki mesaj olayını usage'ın veritabanına yazar.

Kuyruğun nasıl dinlendiği libs/platform'da test ediliyor. Burada worker'ın doğru parçaları
birbirine bağladığına bakıyorum: kuyruk, usage'ın tabloları ve ayarlardaki adresler.
"""

import asyncio
import secrets
import uuid
from collections.abc import AsyncIterator, Callable

import aio_pika
import pytest
from aio_pika.abc import AbstractQueue
from sqlalchemy import func, insert, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.tables import processed_events, usage_records
from usage_service.config import UsageWorkerSettings
from usage_service.worker import run

pytestmark = pytest.mark.anyio


@pytest.fixture
async def queue(rabbitmq_url: str) -> AsyncIterator[AbstractQueue]:
    """Bu teste ait geçici bir kuyruk. Gerçek usage.events'e dokunulmaz."""
    connection = await aio_pika.connect_robust(rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        queue = await channel.declare_queue(f"test.usage.{secrets.token_hex(4)}", durable=True)
        yield queue
        await queue.delete(if_unused=False, if_empty=False)


async def _wait_for_record(engine: AsyncEngine) -> int:
    query = select(func.count()).select_from(usage_records)
    for _ in range(200):
        async with engine.connect() as connection:
            count = int((await connection.execute(query)).scalar_one())
        if count:
            return count
        await asyncio.sleep(0.05)
    return 0


async def test_worker_olayi_kaydeder_ve_istenince_durur(
    engine: AsyncEngine,
    empty_database_url: str,
    rabbitmq_url: str,
    queue: AbstractQueue,
    make_event: Callable[..., bytes],
    test_sender: str,
) -> None:
    settings = UsageWorkerSettings.model_validate(
        {"USAGE_DATABASE_URL": empty_database_url, "RABBITMQ_URL": rabbitmq_url}
    )
    body = make_event("message.completed.v1/valid-member-auto")
    await queue.channel.default_exchange.publish(
        aio_pika.Message(body, user_id=test_sender), routing_key=queue.name
    )
    stop = asyncio.Event()

    task = asyncio.create_task(run(settings, stop, queue=queue.name))
    recorded = await _wait_for_record(engine)
    stop.set()
    await asyncio.wait_for(task, timeout=10)

    assert recorded == 1


async def test_worker_eski_olay_kayitlarini_siler(
    engine: AsyncEngine, empty_database_url: str, rabbitmq_url: str, queue: AbstractQueue
) -> None:
    settings = UsageWorkerSettings.model_validate(
        {"USAGE_DATABASE_URL": empty_database_url, "RABBITMQ_URL": rabbitmq_url}
    )
    async with engine.begin() as connection:
        await connection.execute(
            insert(processed_events).values(
                event_id=uuid.uuid4(),
                event_type="message.completed",
                processed_at=func.now() - text("interval '91 days'"),
            )
        )
    stop = asyncio.Event()

    task = asyncio.create_task(run(settings, stop, queue=queue.name))
    left = 1
    for _ in range(200):
        async with engine.connect() as connection:
            query = select(func.count()).select_from(processed_events)
            left = (await connection.execute(query)).scalar_one()
        if left == 0:
            break
        await asyncio.sleep(0.05)
    stop.set()
    await asyncio.wait_for(task, timeout=10)

    assert left == 0
