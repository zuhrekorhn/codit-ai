"""chat'in arka plan süreci (chat-worker): outbox relay ve yarıda kalan cevapların bekçisi.

API'yle aynı imajda, ayrı bir konteynerde çalışır:
    python -m chat_service.worker

Docker konteyneri durdururken SIGTERM gönderir. Worker o anki turu bitirir ve kapanır.
Relay takılırsa (RelayStuckError) süreç hatayla kapanır, Docker onu yeniden başlatır.
"""

import asyncio
import contextlib
import logging
import signal
import sys

from codit_platform.db import create_engine
from codit_platform.log import configure_logging
from codit_platform.outbox_relay import EXCHANGE, run_relay
from codit_platform.telemetry import configure_telemetry

from chat_service.adapters.answers import SqlOpenAnswers
from chat_service.adapters.tables import outbox
from chat_service.application.close_stale_answers import CloseStaleAnswers
from chat_service.config import ChatWorkerSettings

SERVICE = "chat-worker"
WATCHDOG_INTERVAL_SECONDS = 60.0
# Cevap vermeyen bir veritabanı bekçiyi sonsuza kadar bekletmesin.
WATCHDOG_TURN_SECONDS = 30.0

logger = logging.getLogger(__name__)


async def run(
    settings: ChatWorkerSettings, stop: asyncio.Event, *, exchange: str = EXCHANGE
) -> None:
    """stop işaretlenene kadar iki işi birlikte sürdürür. Relay çökerse süreç de kapanır."""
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
            tasks.create_task(_watch(CloseStaleAnswers(SqlOpenAnswers(engine)), stop))
    finally:
        await engine.dispose()


async def _watch(close_stale: CloseStaleAnswers, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            async with asyncio.timeout(WATCHDOG_TURN_SECONDS):
                await close_stale()
        except Exception as error:
            # Geçici bir hata olabilir, bir dakika sonra yeniden denenir.
            logger.error("watchdog.turn_failed", extra={"error": type(error).__name__})
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), WATCHDOG_INTERVAL_SECONDS)


async def _main() -> None:
    settings = ChatWorkerSettings()
    configure_logging(service=SERVICE, level=settings.log_level)
    # Bekleyen izler ve log'lar süreç kapanırken gönderilir (sağlayıcılar bunu kendisi yapar).
    configure_telemetry(None, service=SERVICE, settings=settings)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        # Windows'ta sinyal dinlenemez. Orada Ctrl+C süreci doğrudan keser.
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(signum, stop.set)
    await run(settings, stop)


def main() -> None:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    asyncio.run(_main(), loop_factory=factory)


if __name__ == "__main__":
    main()
