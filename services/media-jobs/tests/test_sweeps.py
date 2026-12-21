"""Süpürmeler (application/sweeps.py), sahte iş deposu, billing ve dosya deposuyla."""

import asyncio
import logging
import uuid
from datetime import timedelta

import pytest

from media_jobs_service.application.sweeps import (
    INTERRUPTED_AFTER,
    NOT_STARTED_AFTER,
    SweepInterrupted,
    SweepUnstarted,
)
from media_jobs_service.ports.file_store import FileStoreBusyError
from media_jobs_service.ports.stale_jobs import InterruptedJob
from media_jobs_service.ports.unavailable import UnavailableError

pytestmark = pytest.mark.anyio


class Jobs:
    def __init__(
        self,
        unstarted: list[uuid.UUID] | None = None,
        interrupted: list[InterruptedJob] | None = None,
    ) -> None:
        self.unstarted = unstarted or []
        self.interrupted = interrupted or []
        self.asked: list[tuple[str, timedelta, int]] = []

    async def close_unstarted(self, *, older_than: timedelta, limit: int) -> list[uuid.UUID]:
        self.asked.append(("unstarted", older_than, limit))
        return self.unstarted

    async def close_interrupted(self, *, older_than: timedelta, limit: int) -> list[InterruptedJob]:
        self.asked.append(("interrupted", older_than, limit))
        return self.interrupted


class Reservations:
    def __init__(self, *, failing: frozenset[uuid.UUID] = frozenset(), slow: float = 0) -> None:
        self.failing = failing
        self.slow = slow
        self.cancelled: list[uuid.UUID] = []

    async def reserve(self, *_: object) -> uuid.UUID:
        raise NotImplementedError

    async def cancel(self, job_id: uuid.UUID) -> None:
        await asyncio.sleep(self.slow)
        if job_id in self.failing:
            raise UnavailableError("billing")
        self.cancelled.append(job_id)


class Files:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.error = error
        self.deleted: list[tuple[str, float]] = []

    async def put(self, key: str, data: bytes, *, wait: float) -> None:
        raise NotImplementedError

    async def get(self, key: str, expected_size: int, *, wait: float) -> bytes:
        raise NotImplementedError

    async def delete(self, key: str, *, wait: float) -> None:
        if self.error is not None:
            raise self.error
        self.deleted.append((key, wait))


def _warnings(caplog: pytest.LogCaptureFixture, message: str) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.message == message and r.levelno == logging.WARNING]


async def test_kapanan_islerin_rezervi_iptal_edilir() -> None:
    ids = [uuid.uuid4(), uuid.uuid4()]
    jobs, reservations = Jobs(unstarted=ids), Reservations()

    assert await SweepUnstarted(jobs, reservations)() is True

    assert jobs.asked == [("unstarted", NOT_STARTED_AFTER, 50)]
    assert reservations.cancelled == ids


async def test_iptali_gitmeyen_is_uyari_yazar_digerleri_yine_iptal_edilir(
    caplog: pytest.LogCaptureFixture,
) -> None:
    first, second = uuid.uuid4(), uuid.uuid4()
    reservations = Reservations(failing=frozenset({first}))

    assert await SweepUnstarted(Jobs(unstarted=[first, second]), reservations)() is False

    assert reservations.cancelled == [second]
    [warning] = _warnings(caplog, "media.reservation_cancel_failed")
    assert warning.job_id == str(first)  # type: ignore[attr-defined]


async def test_tur_suresi_dolunca_kalan_iptaller_birakilir(
    caplog: pytest.LogCaptureFixture,
) -> None:
    ids = [uuid.uuid4() for _ in range(3)]
    reservations = Reservations(slow=0.3)

    # İlk iptal 0,3 sn sürer, ikincisi turun sonuna (0,45 sn) yetişmez.
    sweep = SweepUnstarted(Jobs(unstarted=ids), reservations, turn_seconds=0.45)

    assert await sweep() is False
    assert reservations.cancelled == ids[:1]
    assert [w.job_id for w in _warnings(caplog, "media.reservation_cancel_failed")] == [  # type: ignore[attr-defined]
        str(ids[1]),
        str(ids[2]),
    ]


async def test_kapanacak_is_yoksa_billinge_gidilmez() -> None:
    reservations = Reservations()

    assert await SweepUnstarted(Jobs(), reservations)() is True
    assert reservations.cancelled == []


async def test_yarida_kalan_isin_nesnesi_silinir() -> None:
    interrupted = [
        InterruptedJob(uuid.uuid4(), "ws/dosya-1"),
        InterruptedJob(uuid.uuid4(), "ws/dosya-2"),
    ]
    jobs, files = Jobs(interrupted=interrupted), Files()

    assert await SweepInterrupted(jobs, files, call_seconds=1)() is True

    assert jobs.asked == [("interrupted", INTERRUPTED_AFTER, 50)]
    assert [key for key, _ in files.deleted] == ["ws/dosya-1", "ws/dosya-2"]
    assert all(wait == 2.0 for _, wait in files.deleted)


@pytest.mark.parametrize("error", [UnavailableError("storage"), FileStoreBusyError()])
async def test_silinemeyen_nesne_uyari_yazar(
    error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    job = InterruptedJob(uuid.uuid4(), "ws/dosya")

    assert (
        await SweepInterrupted(Jobs(interrupted=[job]), Files(error=error), call_seconds=1)()
        is False
    )

    [warning] = _warnings(caplog, "files.delete_failed")
    assert warning.job_id == str(job.job_id)  # type: ignore[attr-defined]


async def test_depo_cagrisina_sure_kalmadiysa_silme_baslamaz(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Başlamış depo çağrısı iptal edilemez. Tur bitmeden bitmeyecekse hiç başlamaz."""
    job, files = InterruptedJob(uuid.uuid4(), "ws/dosya"), Files()

    sweep = SweepInterrupted(Jobs(interrupted=[job]), files, call_seconds=39, turn_seconds=30)

    assert await sweep() is False
    assert files.deleted == []
    assert len(_warnings(caplog, "files.delete_failed")) == 1
