"""chat'in arka plan süreci (chat-worker). Şimdilik yalnızca outbox relay'i çalıştırır.

API'yle aynı imajda, ayrı bir konteynerde çalışır:
    python -m chat_service.worker

Docker konteyneri durdururken SIGTERM gönderir. Worker o anki turu bitirir ve kapanır.
Relay takılırsa (RelayStuckError) süreç hatayla kapanır, Docker onu yeniden başlatır.
"""

import asyncio
import contextlib
import signal
import sys

from codit_platform.db import create_engine
from codit_platform.log import configure_logging
from codit_platform.outbox_relay import EXCHANGE, run_relay
from codit_platform.telemetry import configure_telemetry

from chat_service.adapters.tables import outbox
from chat_service.config import ChatWorkerSettings

SERVICE = "chat-worker"


async def run(
    settings: ChatWorkerSettings, stop: asyncio.Event, *, exchange: str = EXCHANGE
) -> None:
    """stop işaretlenene kadar chat'in giden kutusunu boşaltır."""
    engine = create_engine(settings.database_url.get_secret_value())
    try:
        await run_relay(
            engine,
            outbox,
            producer="chat",
            url=settings.rabbitmq_url.get_secret_value(),
            stop=stop,
            exchange=exchange,
        )
    finally:
        await engine.dispose()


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
