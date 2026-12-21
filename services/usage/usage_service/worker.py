"""usage'ın arka plan süreci (usage-worker): mesaj ve yönetici denemesi olaylarını kaydeder,
silinen hesapların kayıtlarını isimsiz yapar ve eski olay kayıtlarını siler.

API'yle aynı imajda, ayrı bir konteynerde çalışır:
    python -m usage_service.worker
"""

import asyncio

from codit_platform.cleanup import run_cleanup
from codit_platform.consumer import Event, Handlers, run_consumer
from codit_platform.db import create_engine
from codit_platform.worker import run_every, run_worker
from sqlalchemy.ext.asyncio import AsyncSession

from usage_service.adapters import daily_costs, media_events, message_events, try_events
from usage_service.adapters.account_events import to_deleted_account
from usage_service.adapters.cleanup import cleanup_steps
from usage_service.adapters.deleted_accounts import SqlDeletedAccounts
from usage_service.adapters.tables import processed_events
from usage_service.adapters.usage_records import SqlUsageRecords
from usage_service.application.delete_account import DeleteAccount
from usage_service.application.record_usage import RecordUsage
from usage_service.config import UsageWorkerSettings

QUEUE = "usage.events"


async def _record_message(session: AsyncSession, event: Event) -> None:
    await RecordUsage(SqlUsageRecords(session))(message_events.to_usage_record(event))


async def _record_media(session: AsyncSession, event: Event) -> None:
    await RecordUsage(SqlUsageRecords(session))(media_events.to_usage_record(event))


async def _record_try(session: AsyncSession, event: Event) -> None:
    await RecordUsage(SqlUsageRecords(session))(try_events.to_usage_record(event))


async def _delete_account(session: AsyncSession, event: Event) -> None:
    await DeleteAccount(SqlDeletedAccounts(session))(to_deleted_account(event))


# İşleyicisi olmayan olay ölü mektup kuyruğuna gider ve orada bekler.
HANDLERS: Handlers = {
    ("message.completed", 1): _record_message,
    ("message.failed", 1): _record_message,
    ("media.completed", 1): _record_media,
    ("media.failed", 1): _record_media,
    ("model.tried", 1): _record_try,
    ("user.deleted", 1): _delete_account,
}


async def run(settings: UsageWorkerSettings, stop: asyncio.Event, *, queue: str = QUEUE) -> None:
    """stop işaretlenene kadar kuyruğu dinler ve saatlik işleri çalıştırır."""
    engine = create_engine(settings.database_url.get_secret_value())
    try:
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(
                run_consumer(
                    engine,
                    processed_events,
                    queue=queue,
                    url=settings.rabbitmq_url.get_secret_value(),
                    handlers=HANDLERS,
                    stop=stop,
                )
            )
            tasks.create_task(run_cleanup(cleanup_steps(engine), stop))
            tasks.create_task(
                run_every(
                    daily_costs.INTERVAL_SECONDS,
                    lambda: daily_costs.measure_daily_costs(engine),
                    stop,
                    name="daily_costs",
                    turn_timeout=daily_costs.TURN_SECONDS,
                )
            )
    finally:
        await engine.dispose()


def main() -> None:
    settings = UsageWorkerSettings()
    run_worker("usage-worker", settings, lambda stop: run(settings, stop))


if __name__ == "__main__":
    main()
