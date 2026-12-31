"""media-jobs-worker: olayları RabbitMQ'ya taşır, yarıda kalan işleri süpürür.

Relay'in ve süpürmelerin kendisi ayrı testlerde. Burada worker'ın parçaları doğru bağladığına
bakıyorum: media-jobs'un tablosu ve adı, billing'in iptal ucu, depo ve ayarlardaki adresler.
Gerçek PostgreSQL, RabbitMQ ve dosya deposuyla çalışır.
"""

import asyncio
import json
import secrets
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import aio_pika
import httpx2
import pytest
from aio_pika.abc import AbstractIncomingMessage, AbstractQueue
from codit_platform.db import create_engine
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.sql_jobs import SqlJobs
from media_jobs_service.adapters.tables import deleted_accounts, media_jobs, metadata
from media_jobs_service.config import MediaJobsWorkerSettings
from media_jobs_service.domain.job import JobRequest, PriceCopy
from media_jobs_service.ports.jobs import Opened
from media_jobs_service.ports.media_costs import MediaCost
from media_jobs_service.worker import run

pytestmark = pytest.mark.anyio

PRICE = PriceCopy("token", 500_000_000, 3_000_000_000, None, None, 1056, 90, 3_213_000, 3_000_000)
COST = MediaCost(uuid.uuid4(), "gorsel-model", "1024x1024", 1024, 1024, PRICE)
# Kök conftest.py'deki Storage. mypy bu servisi ayrı incelediği için o tip buradan görünmüyor.
Storage = Any
EXAMPLES = Path(__file__).parents[3] / "contracts" / "events" / "examples"


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
async def broker(rabbitmq_url: str) -> AsyncIterator[tuple[str, AbstractQueue, str]]:
    """Geçici bir exchange, ona media-jobs'un olaylarıyla bağlı geçici bir kuyruk ve worker'ın
    dinlediği geçici bir kuyruk."""
    connection = await aio_pika.connect_robust(rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        exchange = await channel.declare_exchange(
            f"test.events.{secrets.token_hex(4)}", aio_pika.ExchangeType.TOPIC, auto_delete=True
        )
        queue = await channel.declare_queue(exclusive=True)
        await queue.bind(exchange, routing_key="media.*")
        # Worker kendi bağlantısından okuyacağı için exclusive olamaz.
        inbox = await channel.declare_queue(f"test.media-jobs.{secrets.token_hex(4)}", durable=True)
        await inbox.bind(exchange, routing_key="user.deleted")
        yield exchange.name, queue, inbox.name
        await inbox.delete(if_unused=False, if_empty=False)
        await exchange.delete()


def _settings(engine: AsyncEngine, rabbitmq_url: str, storage: Storage) -> MediaJobsWorkerSettings:
    return MediaJobsWorkerSettings.model_validate(
        {
            "MEDIA_JOBS_DATABASE_URL": engine.url.render_as_string(hide_password=False),
            "RABBITMQ_URL": rabbitmq_url,
            "keycloak_url": "http://keycloak",
            "KEYCLOAK_MEDIA_JOBS_CLIENT_SECRET": "sir",
            "billing_url": "http://billing",
            "MEDIA_JOBS_STORAGE_ENDPOINT": storage.settings.endpoint,
            "MEDIA_JOBS_STORAGE_BUCKET": storage.bucket,
            "MEDIA_JOBS_STORAGE_ACCESS_KEY": storage.settings.access_key.get_secret_value(),
            "MEDIA_JOBS_STORAGE_SECRET_KEY": storage.settings.secret_key.get_secret_value(),
        }
    )


async def _old_job(engine: AsyncEngine, status: str, age: str) -> Any:
    request = JobRequest(
        message_id=uuid.uuid4(),
        conversation_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        model_id=None,
        kind="image",
        options={"aspect": "square", "quality": "low"},
        prompt_bytes=40,
    )
    opened = await SqlJobs(engine).open_reserving(request, COST, 300)
    assert isinstance(opened, Opened)
    ago = func.now() - text(f"interval '{age}'")
    values: dict[str, Any] = {"status": status, "created_at": ago, "reservation_id": uuid.uuid4()}
    if status == "running":
        values |= {"started_at": ago, "file_id": uuid.uuid4()}
    async with engine.begin() as connection:
        await connection.execute(
            update(media_jobs).where(media_jobs.c.id == opened.job.id).values(values)
        )
        return (
            await connection.execute(select(media_jobs).where(media_jobs.c.id == opened.job.id))
        ).one()


async def _messages(queue: AbstractQueue, count: int) -> list[AbstractIncomingMessage]:
    arrived: asyncio.Queue[AbstractIncomingMessage] = asyncio.Queue()
    tag = await queue.consume(arrived.put, no_ack=True)
    try:
        return [await asyncio.wait_for(arrived.get(), 10) for _ in range(count)]
    finally:
        await queue.cancel(tag)


async def test_worker_yarida_kalan_isleri_kapatir_olaylarini_gonderir(
    engine: AsyncEngine,
    rabbitmq_url: str,
    broker: tuple[str, AbstractQueue, str],
    storage: Storage,
) -> None:
    exchange, queue, inbox = broker
    unstarted = await _old_job(engine, "reserved", "3 minutes")
    interrupted = await _old_job(engine, "running", "7 minutes")
    key = f"{interrupted.workspace_id}/{interrupted.file_id}"
    storage.client.put_object(Bucket=storage.bucket, Key=key, Body=b"sifreli")
    cancels: list[dict[str, Any]] = []

    def services(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "keycloak":
            return httpx2.Response(200, json={"access_token": "t-1", "expires_in": 300})
        assert request.headers["Authorization"] == "Bearer t-1"
        assert request.url.path == "/internal/reservations/cancel"
        cancels.append(json.loads(request.content))
        return httpx2.Response(204)

    stop = asyncio.Event()
    settings = _settings(engine, rabbitmq_url, storage)
    task = asyncio.create_task(
        run(
            settings,
            stop,
            exchange=exchange,
            queue=inbox,
            transport=httpx2.MockTransport(services),
        )
    )
    try:
        messages = await _messages(queue, 2)
        stop.set()
        # Durunca süren tur biter, süpürme nesneyi o turda siler.
        await asyncio.wait_for(task, timeout=10)
        listed = storage.client.list_objects_v2(Bucket=storage.bucket, Prefix=key)
    finally:
        stop.set()
        await asyncio.wait_for(task, timeout=10)
        storage.client.delete_object(Bucket=storage.bucket, Key=key)

    payloads = {json.loads(m.body)["payload"]["job_id"]: json.loads(m.body) for m in messages}
    assert {m.routing_key for m in messages} == {"media.failed"}
    assert payloads[str(unstarted.id)]["payload"]["error_code"] == "not_started"
    assert payloads[str(interrupted.id)]["payload"]["error_code"] == "interrupted"
    assert {event["producer"] for event in payloads.values()} == {"media-jobs"}
    assert cancels == [{"source": "media", "ref_id": str(unstarted.id)}]
    # Görev nesneyi yazmış ama kaydedememişti. Süpürme onu da siler.
    assert listed.get("KeyCount") == 0


async def test_worker_hesap_silme_olayini_dinler(
    engine: AsyncEngine,
    rabbitmq_url: str,
    broker: tuple[str, AbstractQueue, str],
    storage: Storage,
    test_sender: str,
) -> None:
    exchange, _, inbox = broker
    workspace_id = uuid.uuid4()
    event = json.loads((EXAMPLES / "user.deleted.v1" / "valid.json").read_text(encoding="utf-8"))
    event["payload"]["workspace_ids"] = [str(workspace_id)]
    stop = asyncio.Event()
    task = asyncio.create_task(
        run(_settings(engine, rabbitmq_url, storage), stop, exchange=exchange, queue=inbox)
    )
    try:
        connection = await aio_pika.connect_robust(rabbitmq_url)
        async with connection:
            channel = await connection.channel()
            target = await channel.get_exchange(exchange)
            await target.publish(
                aio_pika.Message(json.dumps(event).encode(), user_id=test_sender),
                routing_key="user.deleted",
            )
        closed = None
        for _ in range(100):
            async with engine.connect() as db:
                closed = await db.scalar(select(deleted_accounts.c.workspace_id))
            if closed is not None:
                break
            await asyncio.sleep(0.1)
    finally:
        stop.set()
        await asyncio.wait_for(task, timeout=10)

    assert closed == workspace_id


async def test_worker_silinen_hesabin_kaydi_olmayan_nesnesini_siler(
    engine: AsyncEngine,
    rabbitmq_url: str,
    broker: tuple[str, AbstractQueue, str],
    storage: Storage,
) -> None:
    exchange, _, inbox = broker
    workspace_id = uuid.uuid4()
    key = f"{workspace_id}/{uuid.uuid4()}"
    storage.client.put_object(Bucket=storage.bucket, Key=key, Body=b"sifreli")
    async with engine.begin() as connection:
        await connection.execute(
            insert(deleted_accounts).values(workspace_id=workspace_id, user_id=uuid.uuid4())
        )
    stop = asyncio.Event()
    task = asyncio.create_task(
        run(_settings(engine, rabbitmq_url, storage), stop, exchange=exchange, queue=inbox)
    )
    try:
        count = None
        for _ in range(100):
            listed = storage.client.list_objects_v2(Bucket=storage.bucket, Prefix=key)
            count = listed.get("KeyCount")
            if count == 0:
                break
            await asyncio.sleep(0.1)
    finally:
        stop.set()
        await asyncio.wait_for(task, timeout=10)
        storage.client.delete_object(Bucket=storage.bucket, Key=key)

    assert count == 0
