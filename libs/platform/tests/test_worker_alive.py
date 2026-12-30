"""Worker'ın açık olduğunu gösteren kuyruk: worker çalışırken dinleyeni var, durunca yok.

Test gerçek RabbitMQ'da çalışır ve kendi geçici kuyruğunu açar.
"""

import asyncio
import secrets
from collections.abc import AsyncIterator
from typing import Any

import aio_pika
import pytest
from aio_pika.abc import AbstractChannel, AbstractQueue
from codit_platform.worker_alive import run_alive

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def channel(rabbitmq_url: str) -> AsyncIterator[AbstractChannel]:
    # connect_robust bildiği kuyruğu bellekten verir, dinleyen sayısı eski kalır.
    connection = await aio_pika.connect(rabbitmq_url)
    async with connection:
        yield await connection.channel()


@pytest.fixture
async def queue(channel: AbstractChannel) -> AsyncIterator[AbstractQueue]:
    queue = await channel.declare_queue(
        f"test.alive.{secrets.token_hex(4)}", durable=True, arguments={"x-queue-type": "quorum"}
    )
    yield queue
    await queue.delete(if_unused=False, if_empty=False)


async def _wait_for(queue: AbstractQueue, *, consumers: int = 0, messages: int = 0) -> None:
    async with asyncio.timeout(10):
        while True:
            seen = await queue.channel.declare_queue(queue.name, passive=True)
            found = seen.declaration_result
            if (found.consumer_count, found.message_count) == (consumers, messages):
                return
            await asyncio.sleep(0.05)


async def test_kuyrugun_dinleyeni_yalnizca_worker_calisirken_var(
    queue: AbstractQueue, rabbitmq_url: str
) -> None:
    stop = asyncio.Event()

    task = asyncio.create_task(run_alive(queue=queue.name, url=rabbitmq_url, stop=stop))
    await _wait_for(queue, consumers=1)
    stop.set()
    await asyncio.wait_for(task, timeout=10)

    await _wait_for(queue, consumers=0)


async def test_yanlislikla_gelen_mesaj_kuyrukta_birikmez(
    queue: AbstractQueue, channel: AbstractChannel, rabbitmq_url: str
) -> None:
    stop = asyncio.Event()
    await channel.default_exchange.publish(aio_pika.Message(b"x"), routing_key=queue.name)

    task = asyncio.create_task(run_alive(queue=queue.name, url=rabbitmq_url, stop=stop))
    await _wait_for(queue, consumers=1, messages=0)
    stop.set()
    await asyncio.wait_for(task, timeout=10)
