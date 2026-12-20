"""model'in arka plan süreci (model-worker): olayları RabbitMQ'ya taşır ve gönderilmiş
olayları siler.

API'yle aynı imajda, ayrı bir konteynerde çalışır:
    python -m model_service.worker

Durdurulunca o anki turu bitirir ve kapanır (codit_platform.worker). Relay takılırsa
(RelayStuckError) süreç hatayla kapanır, Docker onu yeniden başlatır.
"""

import asyncio

from codit_platform.cleanup import run_cleanup, sent_events
from codit_platform.db import create_engine
from codit_platform.outbox_gauges import run_outbox_gauges
from codit_platform.outbox_relay import EXCHANGE, run_relay
from codit_platform.worker import run_worker

from model_service.adapters.tables import outbox
from model_service.config import ModelWorkerSettings


async def run(
    settings: ModelWorkerSettings, stop: asyncio.Event, *, exchange: str = EXCHANGE
) -> None:
    """stop işaretlenene kadar üç işi birlikte sürdürür. Relay çökerse süreç de kapanır."""
    engine = create_engine(settings.database_url.get_secret_value())
    try:
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(
                run_relay(
                    engine,
                    outbox,
                    producer="model",
                    url=settings.rabbitmq_url.get_secret_value(),
                    stop=stop,
                    exchange=exchange,
                )
            )
            tasks.create_task(run_outbox_gauges(engine, outbox, stop))
            # Gönderilmiş olaylar 7 gün sonra silinir (docs/DATA_RETENTION.md).
            tasks.create_task(run_cleanup({"tbl_outbox": sent_events(engine, outbox)}, stop))
    finally:
        await engine.dispose()


def main() -> None:
    settings = ModelWorkerSettings()
    run_worker("model-worker", settings, lambda stop: run(settings, stop))


if __name__ == "__main__":
    main()
