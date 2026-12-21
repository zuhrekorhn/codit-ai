"""Bekçi: olayı gelmeyen görsel cevabını media-jobs'a sorup kapatır."""

import logging
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest

from chat_service.application.close_waiting_images import (
    STUCK_AFTER,
    WAITING_AFTER,
    CloseWaitingImages,
)
from chat_service.ports.media_conversations import MediaJobsUnavailableError
from chat_service.ports.media_jobs import ImageResult, JobStatus, MediaJob, WaitingImage

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 21, 12, tzinfo=UTC)
FINISHED = NOW - timedelta(minutes=2)
FILE = uuid.uuid4()


def _waiting(minutes: float = 4) -> WaitingImage:
    return WaitingImage(uuid.uuid4(), uuid.uuid4(), NOW - timedelta(minutes=minutes))


class FakeImages:
    def __init__(self, *waiting: WaitingImage, closes: bool = True) -> None:
        self._waiting = list(waiting)
        self._closes = closes
        self.older_than: timedelta | None = None
        self.closed: list[tuple[uuid.UUID, uuid.UUID, ImageResult]] = []

    async def find_waiting(self, older_than: timedelta) -> Sequence[WaitingImage]:
        self.older_than = older_than
        return self._waiting

    async def close(self, answer_id: uuid.UUID, job_id: uuid.UUID, result: ImageResult) -> bool:
        self.closed.append((answer_id, job_id, result))
        return self._closes


class FakeJobs:
    """Her cevabın işi. Hata verilirse onu fırlatır."""

    def __init__(self, job: MediaJob | Exception | None) -> None:
        self._job = job
        self.asked: list[uuid.UUID] = []

    async def by_message(self, message_id: uuid.UUID) -> MediaJob | None:
        self.asked.append(message_id)
        if isinstance(self._job, Exception):
            raise self._job
        return self._job


def _watchdog(images: FakeImages, jobs: FakeJobs) -> CloseWaitingImages:
    return CloseWaitingImages(images, jobs, now=lambda: NOW)


async def test_biten_isin_sonucu_dosyalariyla_yazilir() -> None:
    image = _waiting()
    images = FakeImages(image)
    jobs = FakeJobs(MediaJob("completed", None, (FILE,), FINISHED))

    assert await _watchdog(images, jobs)() == 1

    assert images.older_than == WAITING_AFTER
    assert images.closed == [
        (image.id, image.job_id, ImageResult("completed", None, (FILE,), FINISHED))
    ]


async def test_hata_veren_isin_kodu_yazilir() -> None:
    image = _waiting()
    images = FakeImages(image)

    await _watchdog(images, FakeJobs(MediaJob("failed", "rejected", (), FINISHED)))()

    assert images.closed == [
        (image.id, image.job_id, ImageResult("failed", "rejected", (), FINISHED))
    ]


async def test_hic_acilmamis_is_mesaji_baslamadi_diye_kapatir() -> None:
    image = _waiting()
    images = FakeImages(image)

    await _watchdog(images, FakeJobs(None))()

    assert images.closed == [
        (image.id, image.job_id, ImageResult("failed", "not_started", (), None))
    ]


@pytest.mark.parametrize("status", ["reserving", "reserved", "running"])
async def test_suren_is_beklenir(status: JobStatus) -> None:
    images = FakeImages(_waiting())

    closed = await _watchdog(images, FakeJobs(MediaJob(status, None, (), None)))()

    assert (closed, images.closed) == (0, [])


async def test_cok_uzun_suren_is_icin_uyari_yazilir(caplog: pytest.LogCaptureFixture) -> None:
    long_ago = STUCK_AFTER.total_seconds() / 60 + 1
    images = FakeImages(_waiting(long_ago), _waiting())

    with caplog.at_level(logging.WARNING):
        await _watchdog(images, FakeJobs(MediaJob("running", None, (), None)))()

    assert [record.message for record in caplog.records] == ["chat.media_answer_stuck"]


async def test_media_jobs_cevap_vermezse_tur_biter_mesaj_beklemede_kalir() -> None:
    images = FakeImages(_waiting(), _waiting())
    jobs = FakeJobs(MediaJobsUnavailableError())

    assert await _watchdog(images, jobs)() == 0

    # Biri cevap vermediyse diğerleri de vermez. Tur ilk hatada biter.
    assert (len(jobs.asked), images.closed) == (1, [])


async def test_arada_olay_geldiyse_kapatilmis_sayilmaz() -> None:
    images = FakeImages(_waiting(), closes=False)

    closed = await _watchdog(images, FakeJobs(MediaJob("completed", None, (FILE,), FINISHED)))()

    assert closed == 0


async def test_bir_cevabin_hatasi_digerlerini_bekletmez() -> None:
    class Failing(FakeImages):
        async def close(self, answer_id: uuid.UUID, job_id: uuid.UUID, result: ImageResult) -> bool:
            if not self.closed:
                self.closed.append((answer_id, job_id, result))
                raise ValueError
            return await super().close(answer_id, job_id, result)

    images = Failing(_waiting(), _waiting())

    closed = await _watchdog(images, FakeJobs(MediaJob("completed", None, (FILE,), FINISHED)))()

    assert (closed, len(images.closed)) == (1, 2)
