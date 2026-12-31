"""chat-worker: chat'in olaylarını RabbitMQ'ya taşır, gelen olayları işler, yarıda kalan
cevapları kapatır ve silinme zamanı gelen kayıtları siler.

Relay'in ve dinleyicinin kendisi libs/platform'da test ediliyor. Burada worker'ın doğru parçaları
birbirine bağladığına bakıyorum: chat'in tablosu, chat'in adı ve ayarlardaki adresler.
"""

import asyncio
import json
import secrets
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import aio_pika
import httpx2
import pytest
from aio_pika.abc import AbstractIncomingMessage, AbstractQueue
from codit_platform.db import create_engine
from codit_platform.outbox import write_event
from sqlalchemy import case, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.tables import conversations, messages, metadata, outbox, processed_events
from chat_service.config import ChatWorkerSettings
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import (
    ModelPreference,
    NewConversation,
    NewTurn,
    RequestKey,
    Selection,
)
from chat_service.domain.owner import Guest, Member
from chat_service.worker import run

pytestmark = pytest.mark.anyio
EXAMPLES = Path(__file__).resolve().parents[3] / "contracts" / "events" / "examples"
# model'in harcama kaydı.
SPENDING = {
    "state": "finished",
    "model_id": str(uuid.uuid4()),
    "fallback_from_model_id": None,
    "input_tokens": 12,
    "output_tokens": 7,
    "input_per_mtok": 300,
    "output_per_mtok": 1500,
    "cost": 2,
    "platform_cost": 5,
    "cost_notes": ["counted_text"],
    "usage_estimated": True,
    "latency_ms": 840,
    "system_prompt_version": "v1",
    "reasoning_effort": None,
}


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


def _settings(database_url: str, rabbitmq_url: str) -> ChatWorkerSettings:
    return ChatWorkerSettings.model_validate(
        {
            "CHAT_DATABASE_URL": database_url,
            "RABBITMQ_URL": rabbitmq_url,
            "keycloak_url": "http://keycloak",
            "KEYCLOAK_CHAT_CLIENT_SECRET": "sir",
            "model_url": "http://model",
            "media_jobs_url": "http://media-jobs",
        }
    )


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


@pytest.fixture
async def inbox(rabbitmq_url: str) -> AsyncIterator[AbstractQueue]:
    """Worker'ın dinlediği geçici kuyruk. Gerçek chat.events'e dokunulmaz."""
    connection = await aio_pika.connect_robust(rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        queue = await channel.declare_queue(f"test.chat.{secrets.token_hex(4)}", durable=True)
        yield queue
        await queue.delete(if_unused=False, if_empty=False)


async def _first_message(queue: AbstractQueue, seconds: float = 10) -> AbstractIncomingMessage:
    arrived: asyncio.Queue[AbstractIncomingMessage] = asyncio.Queue()
    tag = await queue.consume(arrived.put, no_ack=True)
    try:
        return await asyncio.wait_for(arrived.get(), seconds)
    finally:
        await queue.cancel(tag)


async def test_worker_chatin_olaylarini_gonderir_ve_istenince_durur(
    database_url: str,
    rabbitmq_url: str,
    broker: tuple[str, AbstractQueue],
    inbox: AbstractQueue,
) -> None:
    exchange, queue = broker
    settings = _settings(database_url, rabbitmq_url)
    engine = create_engine(database_url)
    async with AsyncSession(engine) as session, session.begin():
        event_id = await write_event(
            session, outbox, event_type="message.completed", event_version=1, payload={}
        )
    await engine.dispose()
    stop = asyncio.Event()

    task = asyncio.create_task(run(settings, stop, exchange=exchange, queue=inbox.name))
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
    inbox: AbstractQueue,
) -> None:
    exchange, queue = broker
    settings = _settings(empty_database_url, rabbitmq_url)
    answer_id, auto = uuid.uuid4(), ModelPreference("auto", None)
    selection = Selection("auto", None, uuid.uuid4(), None, None, "none")
    await SqlConversationRepository(engine, cipher).start(
        NewConversation(uuid.uuid4(), Member(uuid.uuid4(), uuid.uuid4()), "Başlık", auto),
        NewTurn(1, uuid.uuid4(), (TextPart("Soru"),), answer_id, selection),
        RequestKey(uuid.uuid4(), "hash"),
    )
    async with engine.begin() as connection:
        await connection.execute(
            update(messages).values(created_at=func.now() - text("interval '8 minutes'"))
        )
    stop = asyncio.Event()

    def services(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "keycloak":
            return httpx2.Response(200, json={"access_token": "t-1", "expires_in": 300})
        assert request.headers["Authorization"] == "Bearer t-1"
        assert request.url.path == f"/internal/completions/{answer_id}/spending"
        return httpx2.Response(200, json=SPENDING)

    transport = httpx2.MockTransport(services)
    task = asyncio.create_task(
        run(settings, stop, exchange=exchange, queue=inbox.name, transport=transport)
    )
    message = await _first_message(queue)
    stop.set()
    await asyncio.wait_for(task, timeout=10)

    assert message.routing_key == "message.failed"
    payload = json.loads(message.body)["payload"]
    assert (payload["cost"], payload["platform_cost"], payload["input_tokens"]) == (2, 5, 12)
    assert json.loads(message.body)["payload"]["message_id"] == str(answer_id)


async def test_worker_bekleyen_olayin_harcamasini_ogrenip_gonderir(
    database_url: str,
    rabbitmq_url: str,
    broker: tuple[str, AbstractQueue],
    inbox: AbstractQueue,
) -> None:
    exchange, queue = broker
    answer_id = uuid.uuid4()
    engine = create_engine(database_url)
    async with AsyncSession(engine) as session, session.begin():
        event_id = await write_event(
            session,
            outbox,
            event_type="message.failed",
            event_version=1,
            payload={"message_id": str(answer_id), "cost": 0},
            hold=timedelta(hours=1),
        )
    await engine.dispose()

    def services(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "keycloak":
            return httpx2.Response(200, json={"access_token": "t-1", "expires_in": 300})
        assert request.url.path == f"/internal/completions/{answer_id}/spending"
        return httpx2.Response(200, json=SPENDING)

    stop = asyncio.Event()
    task = asyncio.create_task(
        run(
            _settings(database_url, rabbitmq_url),
            stop,
            exchange=exchange,
            queue=inbox.name,
            transport=httpx2.MockTransport(services),
        )
    )
    message = await _first_message(queue)
    stop.set()
    await asyncio.wait_for(task, timeout=10)

    assert message.message_id == str(event_id)
    assert json.loads(message.body)["payload"]["cost"] == 2


async def test_worker_silinme_zamani_gelen_kayitlari_siler(
    empty_database_url: str,
    engine: AsyncEngine,
    cipher: DataKeyCipher,
    rabbitmq_url: str,
    broker: tuple[str, AbstractQueue],
    inbox: AbstractQueue,
) -> None:
    exchange, _ = broker
    settings = _settings(empty_database_url, rabbitmq_url)
    auto = ModelPreference("auto", None)
    await SqlConversationRepository(engine, cipher).start(
        NewConversation(uuid.uuid4(), Member(uuid.uuid4(), uuid.uuid4()), "Başlık", auto),
        NewTurn(
            1,
            uuid.uuid4(),
            (TextPart("Soru"),),
            uuid.uuid4(),
            Selection("auto", None, uuid.uuid4(), None, None, "none"),
        ),
        RequestKey(uuid.uuid4(), "hash"),
    )
    ago = func.now() - text("interval '1 hour'")
    async with AsyncSession(engine) as session, session.begin():
        await session.execute(
            update(messages)
            .where(messages.c.role == "assistant")
            .values(status="completed", finish_reason="stop", completed_at=ago)
        )
        await session.execute(update(conversations).values(deleted_at=ago, purge_after=ago))
        await write_event(
            session, outbox, event_type="message.completed", event_version=1, payload={}
        )
        await session.execute(update(outbox).values(published_at=ago - text("interval '8 days'")))
    stop = asyncio.Event()

    task = asyncio.create_task(run(settings, stop, exchange=exchange, queue=inbox.name))
    left = await _rows_left(engine)
    stop.set()
    await asyncio.wait_for(task, timeout=10)

    assert left == 0
    async with engine.connect() as connection:
        purged = (await connection.execute(select(outbox.c.event_type))).scalars().all()
    assert purged == ["conversation.purged"]


async def test_worker_kendi_kuyrugunu_dinler(
    database_url: str,
    rabbitmq_url: str,
    broker: tuple[str, AbstractQueue],
    inbox: AbstractQueue,
    test_sender: str,
) -> None:
    exchange, _ = broker
    settings = _settings(database_url, rabbitmq_url)
    body = (EXAMPLES / "user.registered.v1" / "valid-without-trial.json").read_bytes()
    await inbox.channel.default_exchange.publish(
        aio_pika.Message(body, user_id=test_sender), routing_key=inbox.name
    )
    engine = create_engine(database_url)
    stop = asyncio.Event()

    task = asyncio.create_task(run(settings, stop, exchange=exchange, queue=inbox.name))
    processed = []
    for _ in range(200):
        async with engine.connect() as connection:
            query = select(processed_events.c.event_id)
            processed = [str(row) for row in (await connection.execute(query)).scalars()]
        if processed:
            break
        await asyncio.sleep(0.05)
    stop.set()
    await asyncio.wait_for(task, timeout=10)
    await engine.dispose()

    assert processed == [json.loads(body)["event_id"]]


async def test_uye_olan_misafirin_sohbeti_olayla_hesabina_gecer(
    empty_database_url: str,
    engine: AsyncEngine,
    cipher: DataKeyCipher,
    rabbitmq_url: str,
    broker: tuple[str, AbstractQueue],
    inbox: AbstractQueue,
    test_sender: str,
) -> None:
    exchange, _ = broker
    settings = _settings(empty_database_url, rabbitmq_url)
    body = (EXAMPLES / "user.registered.v1" / "valid-after-trial.json").read_bytes()
    registered = json.loads(body)["payload"]
    selection = Selection("trial", None, uuid.uuid4(), None, None, "none")
    for session_id in (uuid.UUID(registered["trial_session_id"]), uuid.uuid4()):
        await SqlConversationRepository(engine, cipher).start(
            NewConversation(
                uuid.uuid4(), Guest(session_id), "Başlık", ModelPreference("auto", None)
            ),
            NewTurn(1, uuid.uuid4(), (TextPart("Soru"),), uuid.uuid4(), selection),
            RequestKey(uuid.uuid4(), "hash"),
        )
    await inbox.channel.default_exchange.publish(
        aio_pika.Message(body, user_id=test_sender), routing_key=inbox.name
    )
    stop = asyncio.Event()

    task = asyncio.create_task(run(settings, stop, exchange=exchange, queue=inbox.name))
    claimed: list[tuple[uuid.UUID, ...]] = []
    query = select(
        conversations.c.trial_session_id, conversations.c.workspace_id, conversations.c.created_by
    ).where(conversations.c.workspace_id.is_not(None))
    for _ in range(200):
        async with engine.connect() as connection:
            claimed = [tuple(row) for row in (await connection.execute(query)).all()]
        if claimed:
            break
        await asyncio.sleep(0.05)
    stop.set()
    await asyncio.wait_for(task, timeout=10)

    # Başka bir misafirin sohbeti yerinde kalır.
    assert [tuple(str(value) for value in row) for row in claimed] == [
        (registered["trial_session_id"], registered["workspace_id"], registered["user_id"])
    ]


async def _rows_left(engine: AsyncEngine) -> int:
    """Sohbetler ve eski giden olaylar silinene kadar bekler, kalan satır sayısını döner.

    Silme sırasında yazılan conversation.purged sayılmaz. O olay gönderildikten 7 gün sonra silinir.
    """
    left = -1
    old_events = outbox.c.event_type != "conversation.purged"
    for _ in range(200):
        async with engine.connect() as connection:
            left = 0
            for query in (
                select(func.count()).select_from(conversations),
                select(func.count()).select_from(outbox).where(old_events),
            ):
                left += (await connection.execute(query)).scalar_one()
        if left == 0:
            break
        await asyncio.sleep(0.05)
    return left


async def test_worker_olayi_gelmeyen_gorseli_media_jobsa_sorup_kapatir(
    empty_database_url: str,
    engine: AsyncEngine,
    cipher: DataKeyCipher,
    rabbitmq_url: str,
    broker: tuple[str, AbstractQueue],
    inbox: AbstractQueue,
) -> None:
    exchange, _ = broker
    settings = _settings(empty_database_url, rabbitmq_url)
    answer_id, job_id = uuid.uuid4(), uuid.uuid4()
    selection = Selection("auto", None, uuid.uuid4(), None, None, "none")
    await SqlConversationRepository(engine, cipher).start(
        NewConversation(
            uuid.uuid4(),
            Member(uuid.uuid4(), uuid.uuid4()),
            "Başlık",
            ModelPreference("auto", None),
        ),
        NewTurn(1, uuid.uuid4(), (TextPart("Kedi çiz"),), answer_id, selection),
        RequestKey(uuid.uuid4(), "hash"),
    )
    async with engine.begin() as connection:
        # Görsel işini chat'in kendisinin açması #635'te geliyor.
        await connection.execute(
            update(messages).values(
                image_aspect="square",
                image_quality="low",
                media_job_id=case((messages.c.id == answer_id, job_id), else_=None),
                created_at=func.now() - text("interval '4 minutes'"),
            )
        )
    stop = asyncio.Event()
    asked: list[str] = []

    def services(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "keycloak":
            return httpx2.Response(200, json={"access_token": "t-1", "expires_in": 300})
        asked.append(request.url.path)
        return httpx2.Response(404, json={"code": "not_found"})

    transport = httpx2.MockTransport(services)
    task = asyncio.create_task(
        run(settings, stop, exchange=exchange, queue=inbox.name, transport=transport)
    )
    try:
        # Bekçinin ilk turu açılışta çalışır. Mesaj en çok 10 saniye beklenir.
        for _ in range(100):
            answer = await _message(engine, answer_id)
            if answer.status != "pending":
                break
            await asyncio.sleep(0.1)
    finally:
        stop.set()
        await asyncio.wait_for(task, timeout=10)

    assert (answer.status, answer.error_code) == ("failed", "not_started")
    assert f"/internal/jobs/by-message/{answer_id}" in asked


async def _message(engine: AsyncEngine, message_id: uuid.UUID) -> Any:
    async with engine.connect() as connection:
        query = select(messages).where(messages.c.id == message_id)
        return (await connection.execute(query)).one()
