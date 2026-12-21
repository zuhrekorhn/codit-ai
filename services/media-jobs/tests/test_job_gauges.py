"""Görsel işlerinin ölçümleri, gerçek PostgreSQL'de (adapters/job_gauges.py)."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from codit_platform import worker
from codit_platform.db import create_engine
from codit_platform.gauges import LatestGauge
from sqlalchemy import func, text, update
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters import job_gauges
from media_jobs_service.adapters.job_gauges import OUTCOMES, read_jobs, run_job_gauges
from media_jobs_service.adapters.sql_job_results import SqlJobResults
from media_jobs_service.adapters.sql_jobs import SqlJobs, job_from_row
from media_jobs_service.adapters.tables import media_jobs, metadata
from media_jobs_service.domain.amounts import Usage, amounts
from media_jobs_service.domain.job import Job, JobRequest, PriceCopy
from media_jobs_service.ports.job_results import NewFile
from media_jobs_service.ports.jobs import Opened
from media_jobs_service.ports.media_costs import MediaCost

pytestmark = pytest.mark.anyio

PRICE = PriceCopy("token", 500_000_000, 3_000_000_000, None, None, 1056, 90, 3_213_000, 3_000_000)
COST = MediaCost(uuid.uuid4(), "gorsel-model", "1024x1024", 1024, 1024, PRICE)


class _Sent(LatestGauge):
    """Gönderilecek değerleri etiketin değerine göre tutar."""

    def __init__(self) -> None:
        self.values: dict[str, float] = {}

    def set(self, value: float, labels: Any = None) -> None:
        [label] = labels.values()
        self.values[label] = value


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


async def _job(engine: AsyncEngine, status: str, *, age: str = "1 minute") -> Job:
    """status durumunda, age kadar önce açılmış (running ise başlamış) bir iş."""
    request = JobRequest(
        message_id=uuid.uuid4(),
        conversation_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        model_id=None,
        kind="image",
        options={"aspect": "square", "quality": "low"},
        prompt_bytes=40,
    )
    opened = await SqlJobs(engine).open_reserving(request, COST, 300)
    assert isinstance(opened, Opened)
    ago = func.now() - text(f"interval '{age}'")
    changes: dict[str, Any] = {"status": status, "created_at": ago}
    if status != "reserving":
        changes["reservation_id"] = uuid.uuid4()
    if status == "running":
        changes |= {"started_at": ago, "file_id": uuid.uuid4()}
    async with engine.begin() as connection:
        statement = (
            update(media_jobs)
            .where(media_jobs.c.id == opened.job.id)
            .values(changes)
            .returning(*media_jobs.c)
        )
        return job_from_row((await connection.execute(statement)).one())


async def _completed(engine: AsyncEngine) -> Job:
    job = await _job(engine, "running")
    assert job.file_id is not None
    key = f"{job.workspace_id}/{job.file_id}"
    file = NewFile(job.file_id, key, "image/png", 10, 8, 8, b"k", "mk1")
    result = amounts("completed", PRICE, Usage(34, 1056))
    assert await SqlJobResults(engine).complete(job, file, result) == "saved"
    return job


type Values = dict[str, float]


async def _measure(engine: AsyncEngine) -> tuple[Values, Values, Values]:
    open_jobs, oldest_age, finished_jobs = _Sent(), _Sent(), _Sent()
    await read_jobs(engine, open_jobs=open_jobs, oldest_age=oldest_age, finished_jobs=finished_jobs)
    return open_jobs.values, oldest_age.values, finished_jobs.values


async def test_is_yokken_her_seri_sifir_yazilir(engine: AsyncEngine) -> None:
    open_jobs, oldest_age, finished_jobs = await _measure(engine)

    assert open_jobs == {"waiting": 0, "running": 0}
    assert oldest_age == {"waiting": 0, "running": 0}
    # Panodaki oran kartı ve "veri yok" kuralı için 7 sonucun hepsi her turda yazılır.
    assert finished_jobs == dict.fromkeys(OUTCOMES, 0)
    assert len(OUTCOMES) == 7


async def test_acik_isler_bekleyen_ve_calisan_diye_sayilir(engine: AsyncEngine) -> None:
    await _job(engine, "reserving", age="10 seconds")
    await _job(engine, "reserved", age="3 minutes")
    await _job(engine, "running", age="2 minutes")
    await _job(engine, "running", age="5 minutes")

    open_jobs, oldest_age, _ = await _measure(engine)

    assert open_jobs == {"waiting": 2, "running": 2}
    # Bekleyen açılıştan, çalışan başlangıçtan sayılır. En eskisi gösterilir.
    assert 180 <= oldest_age["waiting"] < 190
    assert 300 <= oldest_age["running"] < 310


async def test_son_bir_saatte_kapanan_isler_sonucuna_gore_sayilir(engine: AsyncEngine) -> None:
    results, jobs = SqlJobResults(engine), SqlJobs(engine)
    await _completed(engine)
    await _completed(engine)
    running = await _job(engine, "running")
    assert await results.fail(running, "provider_error", amounts("provider_error", PRICE)) == (
        "failed"
    )
    reserved = await _job(engine, "reserved")
    await jobs.cancel_unstarted(reserved.message_id)
    # Bir saatten önce kapanmış iş sayılmaz.
    old = await _completed(engine)
    async with engine.begin() as connection:
        await connection.execute(
            update(media_jobs)
            .where(media_jobs.c.id == old.id)
            .values(finished_at=func.now() - text("interval '61 minutes'"))
        )

    open_jobs, _, finished_jobs = await _measure(engine)

    assert open_jobs == {"waiting": 0, "running": 0}
    assert finished_jobs == dict.fromkeys(OUTCOMES, 0) | {
        "completed": 2,
        "provider_error": 1,
        "not_started": 1,
    }


async def test_her_turda_olcum_yazilir_ve_basarisi_kaydedilir(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    measured = asyncio.Event()
    succeeded: list[str] = []

    async def read(engine: AsyncEngine) -> None:
        measured.set()

    monkeypatch.setattr(job_gauges, "read_jobs", read)
    monkeypatch.setattr(worker, "task_succeeded", succeeded.append)
    stop = asyncio.Event()
    task = asyncio.create_task(run_job_gauges(engine, stop))

    await asyncio.wait_for(measured.wait(), 5)
    stop.set()
    await asyncio.wait_for(task, 5)

    assert succeeded == ["media_gauges"]
