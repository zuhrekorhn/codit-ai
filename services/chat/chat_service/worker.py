"""chat'in arka plan süreci (chat-worker): outbox relay, yarıda kalan cevapların
bekçisi ve temizlik görevi.

API'yle aynı imajda, ayrı bir konteynerde çalışır:
    python -m chat_service.worker

Durdurulunca o anki turu bitirir ve kapanır (codit_platform.worker). Relay takılırsa
(RelayStuckError) süreç hatayla kapanır, Docker onu yeniden başlatır.
"""

import asyncio

from codit_platform.cleanup import run_cleanup
from codit_platform.db import create_engine
from codit_platform.outbox_relay import EXCHANGE, run_relay
from codit_platform.worker import run_every, run_worker

from chat_service.adapters.answers import SqlOpenAnswers
from chat_service.adapters.cleanup import cleanup_steps
from chat_service.adapters.tables import outbox
from chat_service.application.close_stale_answers import CloseStaleAnswers
from chat_service.config import ChatWorkerSettings

SERVICE = "chat-worker"
WATCHDOG_INTERVAL_SECONDS = 60.0
# Cevap vermeyen bir veritabanı bekçiyi sonsuza kadar bekletmesin.
WATCHDOG_TURN_SECONDS = 30.0


async def run(
    settings: ChatWorkerSettings, stop: asyncio.Event, *, exchange: str = EXCHANGE
) -> None:
    """stop işaretlenene kadar üç işi birlikte sürdürür. Relay çökerse süreç de kapanır."""
    engine = create_engine(settings.database_url.get_secret_value())
    try:
        async with asyncio.TaskGroup() as tasks:
            tasks.create_task(
                run_relay(
                    engine,
                    outbox,
                    producer="chat",
                    url=settings.rabbitmq_url.get_secret_value(),
                    stop=stop,
                    exchange=exchange,
                )
            )
            tasks.create_task(
                run_every(
                    WATCHDOG_INTERVAL_SECONDS,
                    CloseStaleAnswers(SqlOpenAnswers(engine)),
                    stop,
                    name="watchdog",
                    turn_timeout=WATCHDOG_TURN_SECONDS,
                )
            )
            tasks.create_task(run_cleanup(cleanup_steps(engine), stop))
    finally:
        await engine.dispose()


def main() -> None:
    settings = ChatWorkerSettings()
    run_worker(SERVICE, settings, lambda stop: run(settings, stop))


if __name__ == "__main__":
    main()
