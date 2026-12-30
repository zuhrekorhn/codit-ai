"""Kuyruk dinlemeyen worker'ın açık olduğunu RabbitMQ'da gösterir.

Worker'ların HTTP ucu yok. Panelin Sistem sağlığı sayfası worker'ın açık olduğunu kuyruğunu
dinleyen olup olmadığından anlar (ADR 0023). Olay dinlemeyen worker bunun için kendi .alive
kuyruğunu dinler. O kuyruğa hiçbir olay gelmez, onu infra/rabbitmq/definitions.json açar.
"""

import asyncio
import logging

import aio_pika
from aio_pika.abc import AbstractIncomingMessage

from codit_platform.outbox_relay import CONFIRM_TIMEOUT_SECONDS

logger = logging.getLogger(__name__)


async def run_alive(*, queue: str, url: str, stop: asyncio.Event) -> None:
    """stop işaretlenene kadar kuyruğu dinler. Kuyruk yoksa hata verir, worker açılmaz."""

    async def on_message(_: AbstractIncomingMessage) -> None:
        logger.warning("worker_alive.unexpected_message", extra={"queue": queue})

    connection = await aio_pika.connect_robust(url, timeout=CONFIRM_TIMEOUT_SECONDS)
    async with connection:
        channel = await connection.channel()
        source = await channel.get_queue(queue, ensure=True)
        # no_ack: yanlışlıkla gelen bir mesaj kuyrukta birikmez.
        await source.consume(on_message, no_ack=True)
        await stop.wait()
