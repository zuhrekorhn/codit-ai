"""Depo çağrılarının thread havuzu (adapters/storage_pool.py). Çağrılar sahtedir."""

import asyncio
import contextvars
import gc
import logging
import threading
from collections.abc import Sequence
from contextlib import suppress
from typing import Any

import pytest

from media_jobs_service.adapters.storage_pool import StoragePool
from media_jobs_service.ports.file_store import FileStoreBusyError

pytestmark = pytest.mark.anyio


class Calls:
    """Havuzdaki sahte çağrılar. Her çağrı kapı açılana kadar thread'inde bekler."""

    def __init__(self) -> None:
        self.gate = threading.Event()
        self.running = 0
        self.peak = 0
        self.finished = 0
        self._lock = threading.Lock()
        self._loop = asyncio.get_running_loop()
        self._waiters: list[tuple[int, asyncio.Event]] = []

    def wait(self) -> str:
        with self._lock:
            self.running += 1
            self.peak = max(self.peak, self.running)
            self._notify()
        try:
            if not self.gate.wait(5):
                raise TimeoutError
            return threading.current_thread().name
        finally:
            with self._lock:
                self.running -= 1
                self.finished += 1
                self._notify()

    def fail(self) -> None:
        self.wait()
        raise RuntimeError("depo")

    async def reach(self, running: int) -> None:
        """running çağrı aynı anda çalışana kadar bekler."""
        event = asyncio.Event()
        with self._lock:
            if self.running == running:
                return
            self._waiters.append((running, event))
        await asyncio.wait_for(event.wait(), 5)

    def _notify(self) -> None:
        for item in list(self._waiters):
            if item[0] == self.running:
                self._waiters.remove(item)
                self._loop.call_soon_threadsafe(item[1].set)


async def _cancel(tasks: Sequence[asyncio.Task[Any]]) -> None:
    for task in tasks:
        task.cancel()
    for task in tasks:
        with suppress(asyncio.CancelledError):
            await task


async def test_iptal_edilen_cagrinin_jetonu_thread_bitince_birakilir() -> None:
    pool, calls = StoragePool(), Calls()
    tasks = [asyncio.create_task(pool.run(calls.wait, wait=10)) for _ in range(40)]
    await calls.reach(16)

    # Çalışan 16 çağrının ve sırada bekleyen 4'ünün çağıranı vazgeçiyor.
    await _cancel(tasks[:20])
    await asyncio.sleep(0.05)

    # Thread'ler hâlâ çalışıyor, jetonları da onlarda. Yeni çağrı yer bulamaz.
    assert calls.running == 16
    with pytest.raises(FileStoreBusyError):
        await pool.run(calls.wait, wait=0.1)

    calls.gate.set()
    names = await asyncio.gather(*tasks[20:])
    # Jetonlar el değiştirdiği için vazgeçilen thread'lerin bir kısmı hâlâ bitiyor olabilir.
    await calls.reach(0)

    assert all(name.startswith("storage") for name in names)
    assert calls.peak == 16
    assert calls.finished == 36
    pool.close()


async def test_jeton_cagiran_vazgecince_degil_thread_bitince_doner() -> None:
    pool, calls = StoragePool(), Calls()
    first = [asyncio.create_task(pool.run(calls.wait, wait=1)) for _ in range(16)]
    await calls.reach(16)
    await _cancel(first)

    # Jeton erken bırakılsaydı yeni çağrı onu alır, havuzun kuyruğunda süresiz beklerdi.
    async with asyncio.timeout(1):
        with pytest.raises(FileStoreBusyError):
            await pool.run(calls.wait, wait=0.1)

    # Thread'ler bitince 16 jetonun hepsi geri döner.
    calls.gate.set()
    await calls.reach(0)

    # 16 yeni çağrının hepsi aynı anda çalışabiliyorsa 16 jetonun hepsi geri dönmüştür.
    calls.gate.clear()
    second = [asyncio.create_task(pool.run(calls.wait, wait=1)) for _ in range(16)]
    await calls.reach(16)
    calls.gate.set()
    await asyncio.gather(*second)
    pool.close()


async def test_iptal_edilen_cagrinin_hatasi_log_a_dusmez(caplog: pytest.LogCaptureFixture) -> None:
    pool, calls = StoragePool(), Calls()
    task = asyncio.create_task(pool.run(calls.fail, wait=1))
    await calls.reach(1)
    await _cancel([task])

    calls.gate.set()
    await calls.reach(0)
    # Thread fonksiyondan dönünce havuzun future'ı sonucu alır, callback'ler döngüde çalışır.
    await asyncio.sleep(0.2)
    del task
    gc.collect()

    assert [record for record in caplog.records if record.levelno >= logging.ERROR] == []
    pool.close()


async def test_cagiran_beklerse_hatayi_kendisi_alir() -> None:
    pool, calls = StoragePool(), Calls()
    calls.gate.set()

    with pytest.raises(RuntimeError, match="depo"):
        await pool.run(calls.fail, wait=1)
    pool.close()


async def test_indirmeler_doluyken_yazma_ve_silme_yer_bulur() -> None:
    pool, calls = StoragePool(), Calls()
    downloads = [
        asyncio.create_task(pool.run(calls.wait, wait=1, download=True)) for _ in range(16)
    ]
    # İndirmeler toplamın 12'sini alabilir.
    await calls.reach(12)
    await asyncio.sleep(0.05)
    assert calls.running == 12

    # İndirmeleri bekleyenler vazgeçse de thread'ler sürüyor. Kayıt yine yer bulur.
    await _cancel(downloads)
    save = asyncio.create_task(pool.run(calls.wait, wait=1))
    await calls.reach(13)
    with pytest.raises(FileStoreBusyError):
        await pool.run(calls.wait, wait=0.1, download=True)

    calls.gate.set()
    await save
    pool.close()


async def test_yer_beklenen_surede_acilmazsa_depoya_gidilmez() -> None:
    pool, calls = StoragePool(workers=2, downloads=1), Calls()
    busy = [asyncio.create_task(pool.run(calls.wait, wait=1)) for _ in range(2)]
    await calls.reach(2)

    with pytest.raises(FileStoreBusyError):
        await pool.run(calls.wait, wait=0.1)
    assert calls.peak == 2

    calls.gate.set()
    await asyncio.gather(*busy)
    pool.close()


async def test_cagri_cagiranin_baglamini_tasir() -> None:
    """Thread'deki log satırları da isteğin trace_id'sini taşısın."""
    pool = StoragePool()
    request = contextvars.ContextVar[str]("request")
    request.set("istek-1")

    assert await pool.run(request.get, wait=1) == "istek-1"
    pool.close()


async def test_kapanan_havuz_yeni_cagri_kabul_etmez() -> None:
    pool = StoragePool(workers=2, downloads=1)
    pool.close()

    with pytest.raises(RuntimeError):
        await pool.run(lambda: None, wait=1)
    # Jeton geri verildi: bir sonraki deneme de yer bekleyip zaman aşımına düşmüyor.
    with pytest.raises(RuntimeError):
        await pool.run(lambda: None, wait=0)
    with pytest.raises(RuntimeError):
        await pool.run(lambda: None, wait=0)


@pytest.mark.parametrize(("workers", "downloads"), [(16, 0), (16, 16), (4, 8)])
def test_indirme_siniri_toplamdan_kucuk_olmali(workers: int, downloads: int) -> None:
    with pytest.raises(ValueError, match="İndirme sınırı"):
        StoragePool(workers=workers, downloads=downloads)
