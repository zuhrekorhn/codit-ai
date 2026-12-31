"""billing-worker: kuyruktaki olayı işler, saatlik işi çalıştırır ve istenince durur.

Kuyruğun nasıl dinlendiği libs/platform'da test ediliyor. Burada worker'ın doğru parçaları
birbirine bağladığına bakıyorum.
"""

import asyncio
import secrets
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import aio_pika
import pytest
from aio_pika.abc import AbstractQueue
from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.tables import credit_reservations, deleted_accounts
from billing_service.config import BillingWorkerSettings
from billing_service.worker import run

pytestmark = pytest.mark.anyio

EXAMPLES = Path(__file__).parents[3] / "contracts" / "events" / "examples"


@pytest.fixture
async def queue(rabbitmq_url: str) -> AsyncIterator[AbstractQueue]:
    """Bu teste ait geçici bir kuyruk. Gerçek billing.events'e dokunulmaz."""
    connection = await aio_pika.connect_robust(rabbitmq_url)
    async with connection:
        channel = await connection.channel()
        queue = await channel.declare_queue(f"test.billing.{secrets.token_hex(4)}", durable=True)
        yield queue
        await queue.delete(if_unused=False, if_empty=False)


async def test_worker_olayi_isler_temizlik_yapar_ve_durur(
    engine: AsyncEngine,
    empty_database_url: str,
    rabbitmq_url: str,
    queue: AbstractQueue,
    test_sender: str,
) -> None:
    past = datetime.now(UTC) - timedelta(hours=1)
    async with engine.begin() as connection:
        await connection.execute(
            insert(credit_reservations).values(
                workspace_id=uuid.uuid4(),
                source="chat",
                ref_id=uuid.uuid4(),
                is_free=False,
                estimated_millicredits=1,
                status="open",
                created_at=past,
                expires_at=past + timedelta(minutes=15),
            )
        )
    body = (EXAMPLES / "user.deleted.v1" / "valid.json").read_bytes()
    await queue.channel.default_exchange.publish(
        aio_pika.Message(body, user_id=test_sender), routing_key=queue.name
    )
    settings = BillingWorkerSettings.model_validate(
        {"BILLING_DATABASE_URL": empty_database_url, "RABBITMQ_URL": rabbitmq_url}
    )
    stop = asyncio.Event()
    done = (
        select(func.count()).select_from(deleted_accounts).scalar_subquery(),
        select(func.count()).where(credit_reservations.c.status == "expired").scalar_subquery(),
    )

    task = asyncio.create_task(run(settings, stop, queue=queue.name))
    counts = (0, 0)
    for _ in range(200):
        async with engine.connect() as connection:
            counts = tuple((await connection.execute(select(*done))).one())
        if counts == (1, 1):
            break
        await asyncio.sleep(0.05)
    stop.set()
    await asyncio.wait_for(task, timeout=10)

    assert counts == (1, 1)
