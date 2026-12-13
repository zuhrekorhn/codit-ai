"""Servislerin arka plan süreçlerinin (worker) ortak açılışı ve kapanışı.

Docker konteyneri durdururken SIGTERM gönderir. Worker o zaman stop'u işaretler, run elindeki
işi bitirip döner. run hata verirse süreç hatayla kapanır ve Docker onu yeniden başlatır.
"""

import asyncio
import contextlib
import signal
import sys
from collections.abc import Awaitable, Callable

from codit_platform.config import PlatformSettings
from codit_platform.log import configure_logging
from codit_platform.telemetry import configure_telemetry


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
