"""chat-worker: chat'in olaylarını RabbitMQ'ya taşır ve yarıda kalan cevapları kapatır.

Relay'in kendisi libs/platform'da test ediliyor. Burada worker'ın doğru parçaları
birbirine bağladığına bakıyorum: chat'in tablosu, chat'in adı ve ayarlardaki adresler.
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
from sqlalchemy import func, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.tables import messages, metadata, outbox
from chat_service.config import ChatWorkerSettings
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ModelPreference,
    NewConversation,
    NewTurn,
    RequestKey,
    Selection,
)
from chat_service.worker import run

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def database_url(empty_database_url: str) -> str:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    await engine.dispose()
    return empty_database_url


@pytest.fixture
async def broker(rabbitmq_url: str) -> AsyncIterator[tuple[str, AbstractQueue]]:
    """Geçici bir exchange ve ona chat'in olaylarıyla bağlı geçici bir kuyruk."""
    connection = await aio_pika.connect_robust(rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        exchange = await channel.declare_exchange(
            f"test.events.{secrets.token_hex(4)}", aio_pika.ExchangeType.TOPIC, auto_delete=True
        )
        queue = await channel.declare_queue(exclusive=True)
        await queue.bind(exchange, routing_key="message.*")
        yield exchange.name, queue
        await exchange.delete()


async def _first_message(queue: AbstractQueue, seconds: float = 10) -> AbstractIncomingMessage:
    arrived: asyncio.Queue[AbstractIncomingMessage] = asyncio.Queue()
    tag = await queue.consume(arrived.put, no_ack=True)
    try:
        return await asyncio.wait_for(arrived.get(), seconds)
    finally:
        await queue.cancel(tag)


async def test_worker_chatin_olaylarini_gonderir_ve_istenince_durur(
    database_url: str, rabbitmq_url: str, broker: tuple[str, AbstractQueue]
) -> None:
    exchange, queue = broker
    settings = ChatWorkerSettings.model_validate(
        {"CHAT_DATABASE_URL": database_url, "RABBITMQ_URL": rabbitmq_url}
    )
    engine = create_engine(database_url)
    async with AsyncSession(engine) as session, session.begin():
        event_id = await write_event(
            session, outbox, event_type="message.completed", event_version=1, payload={}
        )
    await engine.dispose()
    stop = asyncio.Event()

    task = asyncio.create_task(run(settings, stop, exchange=exchange))
    message = await _first_message(queue)
    stop.set()
    await asyncio.wait_for(task, timeout=10)

    assert message.message_id == str(event_id)
    assert json.loads(message.body)["producer"] == "chat"


async def test_worker_yarida_kalan_cevabi_kapatir(
    empty_database_url: str,
    engine: AsyncEngine,
    cipher: DataKeyCipher,
    rabbitmq_url: str,
    broker: tuple[str, AbstractQueue],
) -> None:
    exchange, queue = broker
    settings = ChatWorkerSettings.model_validate(
        {"CHAT_DATABASE_URL": empty_database_url, "RABBITMQ_URL": rabbitmq_url}
    )
    answer_id, auto = uuid.uuid4(), ModelPreference("auto", None)
    selection = Selection("auto", None, uuid.uuid4(), None, None, "none")
    await SqlConversationRepository(engine, cipher).start(
        NewConversation(uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), "Başlık", auto),
        NewTurn(1, uuid.uuid4(), (TextPart("Soru"),), answer_id, selection),
        RequestKey(uuid.uuid4(), "hash"),
    )
    async with engine.begin() as connection:
        await connection.execute(
            update(messages).values(created_at=func.now() - text("interval '8 minutes'"))
        )
    stop = asyncio.Event()

    task = asyncio.create_task(run(settings, stop, exchange=exchange))
    message = await _first_message(queue)
    stop.set()
    await asyncio.wait_for(task, timeout=10)

    assert message.routing_key == "message.failed"
    assert json.loads(message.body)["payload"]["message_id"] == str(answer_id)
