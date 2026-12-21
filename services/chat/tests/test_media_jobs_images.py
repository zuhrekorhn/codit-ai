"""media-jobs'ta görsel işi açan, başlatan ve iptal eden istemci. media-jobs sahtedir."""

import json
import logging
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest
from codit_platform.http_client import ServiceClient

from chat_service.adapters.media_jobs_images import HttpImageJobs
from chat_service.domain.image import ImageOptions
from chat_service.ports.credits import (
    InsufficientCreditError,
    SpendingLimitedError,
    WorkspaceClosedError,
)
from chat_service.ports.image_jobs import (
    ImageJobRefusedError,
    ImageJobRequest,
    ImageModelNotAvailableError,
    OpenedImageJob,
)
from chat_service.ports.media_conversations import MediaJobsUnavailableError

pytestmark = pytest.mark.anyio

MESSAGE, JOB, MODEL = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
REQUEST = ImageJobRequest(
    MESSAGE, uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), None, ImageOptions("square", "low"), 12
)


def _job(**changes: Any) -> dict[str, Any]:
    return {
        "id": str(JOB),
        "message_id": str(MESSAGE),
        "conversation_id": str(REQUEST.conversation_id),
        "workspace_id": str(REQUEST.workspace_id),
        "model_id": str(MODEL),
        "kind": "image",
        "options": {"aspect": "square", "quality": "low"},
        "status": "reserved",
        "error_code": None,
        "estimated_cost": 4_100_000,
        "cost": None,
        "platform_cost": None,
        "file_ids": [],
        "created_at": "2026-12-21T12:00:00Z",
        "started_at": None,
        "finished_at": None,
    } | changes


class MediaJobs:
    def __init__(self) -> None:
        self.answers: dict[str, tuple[int, Any, dict[str, str]]] = {}
        self.requests: list[tuple[str, dict[str, Any]]] = []

    def answer(self, path: str, status: int, body: Any = None, **headers: str) -> None:
        self.answers[path] = (status, body, headers)

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append((request.url.path, json.loads(request.content)))
        status, body, headers = self.answers[request.url.path]
        if body is None:
            return httpx2.Response(status, headers=headers)
        return httpx2.Response(status, json=body, headers=headers)


@pytest.fixture
def media_jobs() -> MediaJobs:
    return MediaJobs()


@pytest.fixture
async def jobs(media_jobs: MediaJobs) -> AsyncIterator[HttpImageJobs]:
    transport = httpx2.MockTransport(media_jobs)
    async with ServiceClient(
        "media-jobs", "http://media-jobs", transport=transport, retry_base_delay=0
    ) as client:
        yield HttpImageJobs(client)


@pytest.mark.parametrize("status", [200, 201])
async def test_acilan_isin_kimligi_ve_modeli_doner(
    jobs: HttpImageJobs, media_jobs: MediaJobs, status: int
) -> None:
    media_jobs.answer("/internal/jobs", status, _job())

    assert await jobs.create(REQUEST) == OpenedImageJob(JOB, MODEL, "reserved", None)
    assert media_jobs.requests == [
        (
            "/internal/jobs",
            {
                "message_id": str(MESSAGE),
                "conversation_id": str(REQUEST.conversation_id),
                "workspace_id": str(REQUEST.workspace_id),
                "user_id": str(REQUEST.user_id),
                "model_id": None,
                "kind": "image",
                "options": {"aspect": "square", "quality": "low"},
                "prompt_bytes": 12,
            },
        )
    ]


async def test_kapanmis_is_son_haliyle_doner(jobs: HttpImageJobs, media_jobs: MediaJobs) -> None:
    media_jobs.answer("/internal/jobs", 200, _job(status="failed", error_code="not_started"))

    assert await jobs.create(REQUEST) == OpenedImageJob(JOB, MODEL, "failed", "not_started")


async def test_kredi_yetmezse_kredi_hatasi_doner(
    jobs: HttpImageJobs, media_jobs: MediaJobs
) -> None:
    problem = {"code": "insufficient_credit", "available_cost": 10, "required_cost": 4_100_000}
    media_jobs.answer("/internal/jobs", 402, problem)

    with pytest.raises(InsufficientCreditError) as error:
        await jobs.create(REQUEST)

    assert error.value.available_cost == 10


async def test_gunluk_fren_kodu_ve_bekleme_suresi_doner(
    jobs: HttpImageJobs, media_jobs: MediaJobs
) -> None:
    media_jobs.answer(
        "/internal/jobs",
        429,
        {"code": "daily_limit_reached", "available_cost": 0},
        **{"Retry-After": "90"},
    )

    with pytest.raises(SpendingLimitedError) as error:
        await jobs.create(REQUEST)

    assert (error.value.code, error.value.retry_after) == ("daily_limit_reached", "90")


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (409, {"code": "workspace_closed"}, WorkspaceClosedError),
        (409, {"code": "job_conflict"}, ImageJobRefusedError),
        (409, {"code": "job_cancelled"}, ImageJobRefusedError),
        (422, {"code": "model_not_available"}, ImageModelNotAvailableError),
        (422, {"code": "validation_failed"}, MediaJobsUnavailableError),
        (403, {"code": "forbidden"}, MediaJobsUnavailableError),
        (503, {"code": "service_unavailable"}, MediaJobsUnavailableError),
        (201, {"id": "bozuk"}, MediaJobsUnavailableError),
    ],
)
async def test_retler_kendi_hatasiyla_doner(
    jobs: HttpImageJobs,
    media_jobs: MediaJobs,
    status: int,
    body: dict[str, Any],
    expected: type[Exception],
) -> None:
    media_jobs.answer("/internal/jobs", status, body)

    with pytest.raises(expected):
        await jobs.create(REQUEST)


async def test_kod_hatasi_log_a_yazilir(
    jobs: HttpImageJobs, media_jobs: MediaJobs, caplog: pytest.LogCaptureFixture
) -> None:
    media_jobs.answer("/internal/jobs", 403, {"code": "forbidden"})

    with caplog.at_level(logging.ERROR), pytest.raises(MediaJobsUnavailableError):
        await jobs.create(REQUEST)

    assert [record.message for record in caplog.records] == ["media.create_job_refused"]


@pytest.mark.parametrize(
    ("status", "body", "outcome"),
    [
        (202, _job(status="running"), "started"),
        (200, _job(status="running"), "started"),
        (409, {"code": "job_closed"}, "closed"),
        (404, {"code": "not_found"}, "missing"),
    ],
)
async def test_baslatmanin_sonucu_doner(
    jobs: HttpImageJobs, media_jobs: MediaJobs, status: int, body: Any, outcome: str
) -> None:
    media_jobs.answer("/internal/jobs/start", status, body)

    assert await jobs.start(MESSAGE, "Kedi çiz") == outcome
    assert media_jobs.requests[0] == (
        "/internal/jobs/start",
        {"message_id": str(MESSAGE), "prompt": "Kedi çiz"},
    )


async def test_baslatilamayan_is_tekrar_denenir_sonra_hata_verir(
    jobs: HttpImageJobs, media_jobs: MediaJobs
) -> None:
    media_jobs.answer("/internal/jobs/start", 503, {"code": "service_unavailable"})

    with pytest.raises(MediaJobsUnavailableError):
        await jobs.start(MESSAGE, "Kedi çiz")

    # Bir istek ve en fazla 2 tekrar (media-jobs.yaml, startJob).
    assert len(media_jobs.requests) == 3


async def test_reddedilen_metin_log_a_yazilmaz(
    jobs: HttpImageJobs, media_jobs: MediaJobs, caplog: pytest.LogCaptureFixture
) -> None:
    media_jobs.answer("/internal/jobs/start", 422, {"code": "validation_failed"})

    with caplog.at_level(logging.DEBUG), pytest.raises(MediaJobsUnavailableError):
        await jobs.start(MESSAGE, "Gizli metin")

    assert "Gizli metin" not in caplog.text


@pytest.mark.parametrize(
    ("status", "body", "outcome"),
    [(204, None, "cancelled"), (409, {"code": "job_started"}, "started")],
)
async def test_iptalin_sonucu_doner(
    jobs: HttpImageJobs, media_jobs: MediaJobs, status: int, body: Any, outcome: str
) -> None:
    media_jobs.answer("/internal/jobs/cancel", status, body)

    assert await jobs.cancel(MESSAGE) == outcome
    assert media_jobs.requests == [("/internal/jobs/cancel", {"message_id": str(MESSAGE)})]


async def test_iptal_edilemezse_hata_verir(jobs: HttpImageJobs, media_jobs: MediaJobs) -> None:
    media_jobs.answer("/internal/jobs/cancel", 503, {"code": "service_unavailable"})

    with pytest.raises(MediaJobsUnavailableError):
        await jobs.cancel(MESSAGE)
