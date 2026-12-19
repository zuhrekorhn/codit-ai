"""billing'in arka plan süreci (billing-worker): süresi dolan rezervleri ve kredileri kapatır,
eski kayıtları siler. Cevap olaylarını da #318'den sonra bu süreç işleyecek.

API'yle aynı imajda, ayrı bir konteynerde çalışır:
    python -m billing_service.worker
"""

import asyncio

from codit_platform.cleanup import run_cleanup
from codit_platform.db import create_engine
from codit_platform.worker import run_worker

from billing_service.adapters.cleanup import cleanup_steps
from billing_service.config import BillingSettings


async def run(settings: BillingSettings, stop: asyncio.Event) -> None:
    """stop işaretlenene kadar saatte bir temizlik yapar."""
    engine = create_engine(settings.database_url.get_secret_value())
    try:
        await run_cleanup(cleanup_steps(engine), stop)
    finally:
        await engine.dispose()


def main() -> None:
    settings = BillingSettings()
    run_worker("billing-worker", settings, lambda stop: run(settings, stop))


if __name__ == "__main__":
    main()
