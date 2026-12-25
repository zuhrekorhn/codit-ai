"""startJob'un kullanım durumu (application/start_job.py). Sahte iş deposu, model ve billing.
Uç ve gerçek veritabanıyla yarışlar test_start_job_api.py'de."""

import asyncio
import base64
import logging
import os
import uuid
from collections.abc import AsyncIterator, Mapping
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from media_fakes import FakeImageProvider, FakeKeyFaults
from pydantic import SecretStr

from media_jobs_service.adapters.file_cipher import AesFileCipher
from media_jobs_service.application.errors import JobClosedError, JobNotFoundError
from media_jobs_service.application.image_generation import GenerationParts, GeneratorLimits
from media_jobs_service.application.image_generators import ImageGenerators, TooManyImagesError
from media_jobs_service.application.start_job import StartJob
from media_jobs_service.domain.amounts import Amounts
from media_jobs_service.domain.job import ErrorCode, Job, PriceCopy
from media_jobs_service.domain.prompt import PromptRejectedError
from media_jobs_service.ports.job_results import Completed, Failed, NewFile
from media_jobs_service.ports.jobs import Cancelled, CancelResult
from media_jobs_service.ports.media_costs import MediaCost, ModelNotAvailableError
from media_jobs_service.ports.unavailable import UnavailableError

pytestmark = pytest.mark.anyio

PRICE = PriceCopy("token", 500_000_000, 3_000_000_000, None, None, 1056, 200, 11_193_000, 3_268_000)
PROMPT = "deniz kenarında bir fener"


def _job(status: str = "reserved", **changes: Any) -> Job:
    job = Job(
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
        prompt_bytes=len(PROMPT.encode()),
        status=status,  # type: ignore[arg-type]
        error_code=None,
        reservation_id=uuid.uuid4(),
        max_duration_seconds=300,
        price=PRICE,
        file_id=None,
        input_tokens=None,
        output_tokens=None,
        cost=None,
        platform_cost=None,
        cost_notes=(),
        usage_estimated=False,
        created_at=datetime.now(UTC),
        started_at=None,
        finished_at=None,
    )
    return replace(job, **changes)


def _running(job: Job) -> Job:
    return replace(job, status="running", started_at=datetime.now(UTC), file_id=uuid.uuid4())


class _Jobs:
    """find her çağrıda sıradaki cevabı verir, sonuncusunu tekrarlar."""

    def __init__(self, *found: Job | Cancelled | None, running: Job | None = None) -> None:
        self.found = list(found)
        self.running = running
        self.marked: list[uuid.UUID] = []
        self.cancelled: list[uuid.UUID] = []
        self.cancel_state = "closed"

    async def find(self, message_id: uuid.UUID) -> Job | Cancelled | None:
        return self.found.pop(0) if len(self.found) > 1 else self.found[0]

    async def mark_running(self, job_id: uuid.UUID) -> Job | None:
        self.marked.append(job_id)
        return self.running

    async def cancel_unstarted(self, message_id: uuid.UUID) -> CancelResult:
        self.cancelled.append(message_id)
        return CancelResult(self.cancel_state, None)  # type: ignore[arg-type]


class _Costs:
    def __init__(self, answer: Exception | str = "ok") -> None:
        self.answer = answer

    async def estimate(
        self,
        model_id: uuid.UUID | None,
        options: Mapping[str, str],
        prompt_bytes: int | None,
        conversation_id: uuid.UUID | None = None,
    ) -> MediaCost:
        assert prompt_bytes is None
        if self.answer == "hang":
            await asyncio.Event().wait()
        if isinstance(self.answer, Exception):
            raise self.answer
        return MediaCost(uuid.uuid4(), "gorsel-model", "1024x1024", 1024, 1024, PRICE)


class _Reservations:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.cancelled: list[uuid.UUID] = []

    async def cancel(self, job_id: uuid.UUID) -> None:
        self.cancelled.append(job_id)
        if self.error is not None:
            raise self.error


class _Results:
    async def complete(self, job: Job, file: NewFile, amounts: Amounts) -> Completed:
        return "saved"

    async def fail(self, job: Job, code: ErrorCode, amounts: Amounts) -> Failed:
        return "failed"


class _Store:
    async def put(self, key: str, data: bytes, *, wait: float) -> None:
        pass

    async def get(self, key: str, expected_size: int, *, wait: float) -> bytes:
        raise AssertionError("okunmaz")

    async def delete(self, key: str, *, wait: float) -> None:
        pass


@pytest.fixture
async def generators() -> AsyncIterator[ImageGenerators]:
    cipher = AesFileCipher(SecretStr(f"mk1={base64.b64encode(os.urandom(32)).decode()}"))
    parts = GenerationParts(
        FakeImageProvider("hang"), _Results(), _Store(), cipher, FakeKeyFaults()
    )
    limits = GeneratorLimits(max_running=1, shutdown_save=0.2, shutdown_cancel=0.1)
    generators = ImageGenerators(parts, limits)
    yield generators
    await generators.shutdown()


def _start(
    jobs: _Jobs,
    generators: ImageGenerators,
    costs: _Costs | None = None,
    reservations: _Reservations | None = None,
) -> StartJob:
    # Sahteler portların yalnızca startJob'un kullandığı kısmını taşır.
    return StartJob(
        cast(Any, jobs),
        costs or _Costs(),
        cast(Any, reservations or _Reservations()),
        generators,
        model_check_seconds=0.1,
    )


def _slot_is_free(generators: ImageGenerators) -> bool:
    try:
        generators.acquire().release()
    except TooManyImagesError:
        return False
    return True


async def test_reserved_is_running_olur_ve_gorev_baslar(generators: ImageGenerators) -> None:
    job = _job()
    jobs = _Jobs(job, running=_running(job))

    view, started = await _start(jobs, generators)(job.message_id, PROMPT)

    assert started
    assert (view.job.status, view.file_ids) == ("running", [])
    assert jobs.marked == [job.id]
    assert generators.running == 1
    assert not _slot_is_free(generators)


async def test_baslamis_is_ikinci_kez_baslatilmaz(generators: ImageGenerators) -> None:
    running = _running(_job())
    jobs = _Jobs(running)

    view, started = await _start(jobs, generators)(running.message_id, PROMPT)

    assert (view.job, started) == (running, False)
    assert (jobs.marked, generators.running) == ([], 0)


@pytest.mark.parametrize(
    ("found", "error"),
    [
        (None, JobNotFoundError),
        (Cancelled(), JobNotFoundError),
        (_job("reserving"), UnavailableError),
        (_job("completed"), JobClosedError),
        (_job("failed", error_code="not_started"), JobClosedError),
    ],
    ids=["yok", "iptal-izi", "reserving", "completed", "failed"],
)
async def test_reserved_olmayan_is_baslamaz(
    found: Any, error: type[Exception], generators: ImageGenerators
) -> None:
    jobs = _Jobs(found)

    with pytest.raises(error):
        await _start(jobs, generators)(uuid.uuid4(), PROMPT)

    assert jobs.marked == []
    assert _slot_is_free(generators)


@pytest.mark.parametrize(
    ("prompt", "code"),
    [("   ", "empty"), (PROMPT + "!", "too_long"), ("\ud800", "invalid")],
    ids=["bos", "bayt", "vekil"],
)
async def test_kurala_uymayan_metin_yer_almadan_reddedilir(
    prompt: str, code: str, generators: ImageGenerators
) -> None:
    jobs = _Jobs(_job())

    with pytest.raises(PromptRejectedError) as raised:
        await _start(jobs, generators)(uuid.uuid4(), prompt)

    assert raised.value.code == code
    assert jobs.marked == []
    assert _slot_is_free(generators)


async def test_surecte_yer_yoksa_is_reserved_kalir(generators: ImageGenerators) -> None:
    jobs = _Jobs(_job())
    held = generators.acquire()

    with pytest.raises(TooManyImagesError):
        await _start(jobs, generators)(uuid.uuid4(), PROMPT)

    assert jobs.marked == []
    held.release()


async def test_model_pasiflestiyse_is_kapanir_ve_rezerv_iptal_edilir(
    generators: ImageGenerators,
) -> None:
    job = _job()
    jobs, reservations = _Jobs(job), _Reservations()
    start = _start(jobs, generators, _Costs(ModelNotAvailableError()), reservations)

    with pytest.raises(JobClosedError):
        await start(job.message_id, PROMPT)

    assert (jobs.cancelled, reservations.cancelled, jobs.marked) == ([job.message_id], [job.id], [])
    assert _slot_is_free(generators)


async def test_rezervin_iptali_gitmezse_de_is_kapanmis_sayilir(
    generators: ImageGenerators, caplog: pytest.LogCaptureFixture
) -> None:
    job = _job()
    reservations = _Reservations(UnavailableError("billing"))
    start = _start(_Jobs(job), generators, _Costs(ModelNotAvailableError()), reservations)

    with pytest.raises(JobClosedError):
        await start(job.message_id, PROMPT)

    assert "media.reservation_cancel_failed" in [record.message for record in caplog.records]


async def test_model_pasiflesirken_baska_istek_baslattiysa_onun_hali_doner(
    generators: ImageGenerators,
) -> None:
    job = _job()
    jobs = _Jobs(job, _running(job))
    jobs.cancel_state = "running"

    view, started = await _start(jobs, generators, _Costs(ModelNotAvailableError()))(
        job.message_id, PROMPT
    )

    assert (view.job.status, started) == ("running", False)
    assert _slot_is_free(generators)


@pytest.mark.parametrize("answer", [UnavailableError("model"), "hang"], ids=["hata", "takilan"])
async def test_modele_ulasilamazsa_gorsel_yine_baslar(
    answer: Any, generators: ImageGenerators, caplog: pytest.LogCaptureFixture
) -> None:
    job = _job()
    jobs = _Jobs(job, running=_running(job))

    _, started = await _start(jobs, generators, _Costs(answer))(job.message_id, PROMPT)

    assert started
    record = next(r for r in caplog.records if r.message == "media.model_check_skipped")
    assert record.levelno == logging.WARNING


@pytest.mark.parametrize(
    ("after", "expected"),
    [("running", "running"), ("failed", JobClosedError)],
    ids=["baskasi-baslatti", "kapandi"],
)
async def test_running_yazilamazsa_yer_birakilir(
    after: str, expected: Any, generators: ImageGenerators
) -> None:
    job = _job()
    now = _running(job) if after == "running" else _job("failed", error_code="not_started")
    jobs = _Jobs(job, now, running=None)

    if isinstance(expected, type):
        with pytest.raises(expected):
            await _start(jobs, generators)(job.message_id, PROMPT)
    else:
        view, started = await _start(jobs, generators)(job.message_id, PROMPT)
        assert (view.job.status, started) == (expected, False)

    assert jobs.marked == [job.id]
    assert generators.running == 0
    assert _slot_is_free(generators)
