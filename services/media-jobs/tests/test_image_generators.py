"""Süreçteki görsel görevleri: sınır ve kapanış (application/image_generators.py)."""

import asyncio
import base64
import os
import time
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from media_fakes import FakeImageProvider, FakeKeyFaults
from pydantic import SecretStr

from media_jobs_service.adapters.file_cipher import AesFileCipher
from media_jobs_service.application.image_generation import GenerationParts, GeneratorLimits
from media_jobs_service.application.image_generators import ImageGenerators, TooManyImagesError
from media_jobs_service.domain.amounts import Amounts
from media_jobs_service.domain.job import ErrorCode, Job, PriceCopy
from media_jobs_service.ports.image_provider import ImageRequest, ImageResult
from media_jobs_service.ports.job_results import Completed, Failed, NewFile

pytestmark = pytest.mark.anyio

PRICE = PriceCopy("token", 500_000_000, 3_000_000_000, None, None, 1056, 200, 11_193_000, 3_268_000)
LIMITS = GeneratorLimits(
    max_running=2,
    deadline=5.0,
    provider_timeout=3.0,
    save_budget=1.0,
    # Varsayılanlar gibi: kayda kalan pay (storage_worst + db_reserve) shutdown_save'e sığar.
    storage_worst=0.2,
    db_attempt=0.2,
    db_reserve=0.2,
    retry_delay=0.01,
    shutdown_provider=0.3,
    shutdown_save=0.5,
    shutdown_cancel=0.1,
)
# asyncio zamanlayıcıyı saatin çözünürlüğü kadar erken uyandırabilir (BaseEventLoop._run_once,
# _clock_resolution). Windows'ta bu 15,6 ms: 0,3 sn'lik bekleme 0,296 sn ölçülebilir. Süreleri
# alt sınırla denetleyen testler bu payı düşer.
EARLY = time.get_clock_info("monotonic").resolution
CIPHER = AesFileCipher(SecretStr(f"mk1={base64.b64encode(os.urandom(32)).decode()}"))


def _job() -> Job:
    now = datetime.now(UTC)
    return Job(
        id=uuid.uuid4(),
        message_id=uuid.uuid4(),
        conversation_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        model_id=uuid.uuid4(),
        requested_model_id=None,
        kind="image",
        options={"aspect": "square", "quality": "low"},
        gateway_model_name="gorsel-model",
        size="1024x1024",
        width=1024,
        height=1024,
        prompt_bytes=10,
        status="running",
        error_code=None,
        reservation_id=uuid.uuid4(),
        max_duration_seconds=300,
        price=PRICE,
        file_id=uuid.uuid4(),
        input_tokens=None,
        output_tokens=None,
        cost=None,
        platform_cost=None,
        cost_notes=(),
        usage_estimated=False,
        created_at=now,
        started_at=now,
        finished_at=None,
    )


class _Results:
    def __init__(self) -> None:
        self.completed: list[uuid.UUID] = []
        self.failed: list[tuple[uuid.UUID, str]] = []

    async def complete(self, job: Job, file: NewFile, amounts: Amounts) -> Completed:
        self.completed.append(job.id)
        return "saved"

    async def fail(self, job: Job, code: ErrorCode, amounts: Amounts) -> Failed:
        self.failed.append((job.id, code))
        return "failed"


class _Store:
    def __init__(self, *, hang: bool = False) -> None:
        self.hang = hang
        self.putting = asyncio.Event()

    async def put(self, key: str, data: bytes, *, wait: float) -> None:
        self.putting.set()
        if self.hang:
            await asyncio.Event().wait()

    async def get(self, key: str, expected_size: int, *, wait: float) -> bytes:
        raise AssertionError("okunmaz")

    async def delete(self, key: str, *, wait: float) -> None:
        pass


def _generators(provider: Any, store: _Store | None = None) -> tuple[ImageGenerators, _Results]:
    results = _Results()
    parts = GenerationParts(provider, results, store or _Store(), CIPHER, FakeKeyFaults())
    return ImageGenerators(parts, LIMITS), results


async def _until_idle() -> None:
    tasks = [task for task in asyncio.all_tasks() if task.get_name().startswith("image-")]
    await asyncio.wait_for(asyncio.wait(tasks), 2)


async def test_surecteki_gorsel_sayisi_sinirlidir_bitince_yer_acilir() -> None:
    generators, results = _generators(FakeImageProvider())
    first, second = generators.acquire(), generators.acquire()

    with pytest.raises(TooManyImagesError):
        generators.acquire()
    second.release()
    second.release()
    third = generators.acquire()
    with pytest.raises(TooManyImagesError):
        generators.acquire()

    job = _job()
    generators.start(first, job, "metin")
    await _until_idle()
    third.release()

    assert results.completed == [job.id]
    generators.acquire()
    generators.acquire()


class _Counting:
    """Sağlayıcıya kaç istek gittiğini sayar."""

    def __init__(self, provider: FakeImageProvider) -> None:
        self._provider = provider
        self.calls = 0

    async def generate(self, request: ImageRequest) -> ImageResult:
        self.calls += 1
        return await self._provider.generate(request)


async def test_kapanista_saglayiciyi_bekleyen_gorev_pencere_bitince_interrupted_olur() -> None:
    generators, results = _generators(FakeImageProvider("hang"))
    jobs = [_job(), _job()]
    for job in jobs:
        generators.start(generators.acquire(), job, "metin")
    await asyncio.sleep(0.05)
    loop = asyncio.get_running_loop()
    started = loop.time()

    await generators.shutdown()

    took = loop.time() - started
    window = LIMITS.shutdown_provider
    assert window - EARLY <= took < window + LIMITS.shutdown_save
    assert sorted(results.failed) == sorted((job.id, "interrupted") for job in jobs)
    assert generators.running == 0


async def test_pencerede_gorseli_gelen_is_tamamlanir() -> None:
    # Medyan görsel ~10 sn, pencere 15 sn: dağıtımda süren görsellerin çoğu kurtulur.
    generators, results = _generators(FakeImageProvider(delay=LIMITS.shutdown_provider / 3))
    job = _job()
    generators.start(generators.acquire(), job, "metin")
    await asyncio.sleep(0.02)
    loop = asyncio.get_running_loop()
    started = loop.time()

    await generators.shutdown()

    assert (results.completed, results.failed) == ([job.id], [])
    # Görsel gelince beklemek biter, pencerenin sonu beklenmez.
    assert loop.time() - started < LIMITS.shutdown_provider


async def test_pencere_surerken_yeni_gorsel_alinmaz() -> None:
    generators, _ = _generators(FakeImageProvider("hang"))
    generators.start(generators.acquire(), _job(), "metin")
    await asyncio.sleep(0.02)
    shutdown = asyncio.create_task(generators.shutdown())
    await asyncio.sleep(0.05)

    with pytest.raises(TooManyImagesError):
        generators.acquire()
    await asyncio.wait_for(shutdown, 2)


async def test_gorev_yokken_kapanis_beklemez() -> None:
    generators, _ = _generators(FakeImageProvider())
    loop = asyncio.get_running_loop()
    started = loop.time()

    await generators.shutdown()

    assert loop.time() - started < LIMITS.shutdown_provider / 3


async def test_kayda_baslamis_gorev_beklenir_yetismezse_hicbir_sey_yazilmaz() -> None:
    store = _Store(hang=True)
    generators, results = _generators(FakeImageProvider(), store)
    generators.start(generators.acquire(), _job(), "metin")
    await asyncio.wait_for(store.putting.wait(), 2)
    loop = asyncio.get_running_loop()
    started = loop.time()

    await generators.shutdown()

    # Depo yazması kesilmedi, kapanışın süresi doldu, görev iptal edildi.
    took = loop.time() - started
    assert LIMITS.shutdown_save - EARLY <= took < LIMITS.shutdown_save + LIMITS.shutdown_cancel + 1
    assert (results.completed, results.failed) == ([], [])
    assert generators.running == 0


async def test_kapanis_basladiktan_sonra_yer_verilmez() -> None:
    generators, _ = _generators(FakeImageProvider())

    await generators.shutdown()

    with pytest.raises(TooManyImagesError):
        generators.acquire()


async def test_yeri_kapanistan_once_alinan_is_de_beklenir_ve_kesilir() -> None:
    provider = _Counting(FakeImageProvider())
    generators, results = _generators(provider)
    # startJob yeri aldı, işi running yazıyor.
    slot = generators.acquire()
    shutdown = asyncio.create_task(generators.shutdown())
    await asyncio.sleep(0.05)
    job = _job()

    generators.start(slot, job, "metin")
    await asyncio.wait_for(shutdown, 2)

    assert results.failed == [(job.id, "interrupted")]
    # Kapanıştan sonra başlayan görev sağlayıcıyı çağırmaz: çağırsaydı ücreti ödenip
    # görseli kaydedilemeyebilirdi.
    assert provider.calls == 0
