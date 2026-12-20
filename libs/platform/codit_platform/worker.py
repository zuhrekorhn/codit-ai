"""Servislerin arka plan süreçlerinin (worker) ortak açılışı ve kapanışı.

Docker konteyneri durdururken SIGTERM gönderir. Worker o zaman stop'u işaretler, run elindeki
işi bitirip döner. run hata verirse süreç hatayla kapanır ve Docker onu yeniden başlatır.
"""

import asyncio
import contextlib
import logging
import signal
import sys
from collections.abc import Awaitable, Callable

from codit_platform.config import PlatformSettings
from codit_platform.gauges import task_succeeded
from codit_platform.log import configure_logging
from codit_platform.telemetry import configure_telemetry

logger = logging.getLogger(__name__)


async def run_every(
    seconds: float,
    job: Callable[[], Awaitable[object]],
    stop: asyncio.Event,
    *,
    name: str,
    turn_timeout: float | None = None,
    first_after: float = 0,
) -> None:
    """stop işaretlenene kadar job'ı düzenli çalıştırır. İlki first_after saniye sonra başlar.

    Hata veren ya da turn_timeout saniyeyi aşan tur log'a yazılır, sıradaki tur yine çalışır.
    Başarıyla biten turun zamanı ölçüm olarak gider. Hatasını kendi yazan job False döner.
    """
    if first_after:
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), first_after)
    while not stop.is_set():
        try:
            async with asyncio.timeout(turn_timeout):
                succeeded = await job() is not False
            if succeeded:
                task_succeeded(name)
        except Exception as error:
            logger.error("periodic.turn_failed", extra={"job": name, "error": type(error).__name__})
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), seconds)


def run_worker(
    service: str, settings: PlatformSettings, run: Callable[[asyncio.Event], Awaitable[None]]
) -> None:
    """Log'u ve izlemeyi kurar, run'ı durma sinyali gelene kadar çalıştırır."""

    async def main() -> None:
        configure_logging(service=service, level=settings.log_level)
        # Bekleyen izler ve log'lar süreç kapanırken gönderilir (sağlayıcılar bunu kendisi yapar).
        configure_telemetry(None, service=service, settings=settings)
        stop = asyncio.Event()
        loop = asyncio.get_running_loop()
        for signum in (signal.SIGTERM, signal.SIGINT):
            # Windows'ta sinyal dinlenemez. Orada Ctrl+C süreci doğrudan keser.
            with contextlib.suppress(NotImplementedError):
                loop.add_signal_handler(signum, stop.set)
        await run(stop)

    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    asyncio.run(main(), loop_factory=factory)
