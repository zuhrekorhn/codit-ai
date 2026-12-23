"""billing'in arka plan süreci (billing-worker): biten cevapların maliyetini krediden düşer,
silinen hesapları kapatır, süresi dolan rezervleri ve kredileri kapatır, eski kayıtları siler,
defteri kontrol eder.

API'yle aynı imajda, ayrı bir konteynerde çalışır:
    python -m billing_service.worker
"""

import asyncio

from codit_platform.cleanup import run_cleanup
from codit_platform.consumer import Handlers, run_consumer
from codit_platform.db import create_engine
from codit_platform.worker import run_every, run_worker

from billing_service.adapters import daily_costs
from billing_service.adapters.account_events import delete_account
from billing_service.adapters.cleanup import cleanup_steps
from billing_service.adapters.ledger_check import (
    FIRST_TURN_AFTER_SECONDS,
    INTERVAL_SECONDS,
    TURN_SECONDS,
    check_ledger,
)
from billing_service.adapters.media_events import settle_media
from billing_service.adapters.message_events import settle_message
from billing_service.adapters.model_events import count_model_request
from billing_service.adapters.tables import processed_events
from billing_service.config import BillingWorkerSettings

QUEUE = "billing.events"

# İşleyicisi olmayan olay ölü mektup kuyruğuna gider ve orada bekler.
HANDLERS: Handlers = {
    ("message.completed", 1): settle_message,
    ("message.failed", 1): settle_message,
    ("media.completed", 1): settle_media,
    ("media.failed", 1): settle_media,
    ("model.tried", 1): count_model_request,
    ("user.deleted", 1): delete_account,
}


async def run(settings: BillingWorkerSettings, stop: asyncio.Event, *, queue: str = QUEUE) -> None:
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
            tasks.create_task(
                run_every(
                    INTERVAL_SECONDS,
                    lambda: check_ledger(engine),
                    stop,
                    name="ledger_check",
                    turn_timeout=TURN_SECONDS,
                    first_after=FIRST_TURN_AFTER_SECONDS,
                )
            )
    finally:
        await engine.dispose()


def main() -> None:
    settings = BillingWorkerSettings()
    run_worker("billing-worker", settings, lambda stop: run(settings, stop))


if __name__ == "__main__":
    main()
