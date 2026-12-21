"""Depo çağrılarının thread havuzu. boto3 senkron, çağrılar bu havuzda çalışır (ADR 0016).

anyio.CapacityLimiter kullanılmıyor: asyncio iptalinde (asyncio.timeout, task.cancel())
to_thread.run_sync hemen dönüyor ve jetonu thread bitmeden bırakıyor. Burada jeton thread
bitince bırakılır. Böylece aynı anda en fazla `workers` depo çağrısı çalışır.

Havuz ve semaforlar composition root'ta (lifespan, worker'ın run'ı) kurulur, olay döngüsüne
bağlıdır.
"""

import asyncio
import contextvars
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial

from media_jobs_service.ports.file_store import FileStoreBusyError

# botocore'un max_pool_connections ayarı da bu kadar.
WORKERS = 16
# İndirmeler toplamın bir kısmını alabilir. Böylece yazma ve silmeye her zaman yer kalır.
DOWNLOADS = 12


class StoragePool:
    def __init__(self, *, workers: int = WORKERS, downloads: int = DOWNLOADS) -> None:
        if not 0 < downloads < workers:
            raise ValueError("İndirme sınırı 0'dan büyük, toplamdan küçük olmalı")
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="storage")
        self._total = asyncio.Semaphore(workers)
        self._downloads = asyncio.Semaphore(downloads)

    async def run[T](self, call: Callable[[], T], *, wait: float, download: bool = False) -> T:
        """call'u havuzda çalıştırır. wait sn içinde yer açılmazsa FileStoreBusyError.

        Çağıran iptal edilirse beklemez, ama thread çalışmaya devam eder ve jeton thread
        bitince bırakılır. O çağrının hatası log'a "never retrieved" olarak düşmez.
        """
        held = await self._acquire(wait, download=download)
        loop = asyncio.get_running_loop()
        try:
            future = loop.run_in_executor(self._executor, contextvars.copy_context().run, call)
        except BaseException:
            # Havuz kapanmışsa thread hiç başlamadı, jeton hemen geri verilir.
            _release(held)
            raise
        future.add_done_callback(partial(_finished, held))
        return await asyncio.shield(future)

    def close(self) -> None:
        """Yeni çağrı kabul edilmez. Süren çağrılar kendi süreleri içinde biter."""
        self._executor.shutdown(wait=False, cancel_futures=True)

    async def _acquire(self, wait: float, *, download: bool) -> list[asyncio.Semaphore]:
        held: list[asyncio.Semaphore] = []
        try:
            async with asyncio.timeout(wait):
                for semaphore in (self._downloads, self._total) if download else (self._total,):
                    await semaphore.acquire()
                    held.append(semaphore)
        except TimeoutError:
            _release(held)
            raise FileStoreBusyError from None
        except BaseException:
            _release(held)
            raise
        return held


def _release(held: list[asyncio.Semaphore]) -> None:
    for semaphore in held:
        semaphore.release()


def _finished(held: list[asyncio.Semaphore], future: asyncio.Future[object]) -> None:
    _release(held)
    if not future.cancelled():
        # Hatayı çağıran await'te alır. Çağıran iptal edildiyse kimse almaz ve asyncio
        # "exception was never retrieved" diye ERROR yazardı.
        future.exception()
