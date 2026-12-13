"""usage'ın arka plan süreci (usage-worker): mesaj olaylarını dinler ve kaydeder.

API'yle aynı imajda, ayrı bir konteynerde çalışır:
    python -m usage_service.worker
"""

import asyncio

from codit_platform.consumer import Event, Handlers, run_consumer
from codit_platform.db import create_engine
from codit_platform.worker import run_worker
from sqlalchemy.ext.asyncio import AsyncSession

from usage_service.adapters.message_events import to_usage_record
from usage_service.adapters.tables import processed_events
from usage_service.adapters.usage_records import SqlUsageRecords
from usage_service.application.record_usage import RecordUsage
from usage_service.config import UsageWorkerSettings

QUEUE = "usage.events"


async def _record_message(session: AsyncSession, event: Event) -> None:
    await RecordUsage(SqlUsageRecords(session))(to_usage_record(event))


# Kuyruğa user.deleted ve medya olayları da bağlı, ama onları henüz kimse yayınlamıyor.
# İşleyicisi yazılmadan yayınlanan olay ölü mektup kuyruğuna gider ve orada bekler.
HANDLERS: Handlers = {
    ("message.completed", 1): _record_message,
    ("message.failed", 1): _record_message,
}


async def run(settings: UsageWorkerSettings, stop: asyncio.Event, *, queue: str = QUEUE) -> None:
    """stop işaretlenene kadar kuyruğu dinler."""
    engine = create_engine(settings.database_url.get_secret_value())
    try:
        await run_consumer(
            engine,
            processed_events,
            queue=queue,
            url=settings.rabbitmq_url.get_secret_value(),
            handlers=HANDLERS,
            stop=stop,
        )
    finally:
        await engine.dispose()


def main() -> None:
    settings = UsageWorkerSettings()
    run_worker("usage-worker", settings, lambda stop: run(settings, stop))


if __name__ == "__main__":
    main()
