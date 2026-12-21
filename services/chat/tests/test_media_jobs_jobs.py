"""media-jobs'tan görsel işinin durumu (adapters/media_jobs_jobs.py).

Ağ MockTransport ile taklit edilir.
"""

import uuid
from datetime import UTC, datetime

import httpx2
import pytest
from codit_platform.http_client import ServiceClient

from chat_service.adapters.media_jobs_jobs import HttpMediaJobs
from chat_service.ports.media_conversations import MediaJobsUnavailableError
from chat_service.ports.media_jobs import MediaJob

pytestmark = pytest.mark.anyio

MESSAGE = uuid.uuid4()
FILE = uuid.uuid4()


def _client(handler: httpx2.MockTransport) -> HttpMediaJobs:
    return HttpMediaJobs(
        ServiceClient("media-jobs", "http://media-jobs", transport=handler, retry_base_delay=0)
    )


def _job(**fields: object) -> dict[str, object]:
    """Sözleşmedeki Job'un bütün alanları. Okunmayanlar da gelir, okuyucu onları atlar."""
    job: dict[str, object] = {
        "id": str(uuid.uuid4()),
        "message_id": str(MESSAGE),
        "conversation_id": str(uuid.uuid4()),
        "workspace_id": str(uuid.uuid4()),
        "model_id": str(uuid.uuid4()),
        "kind": "image",
        "options": {"aspect": "square", "quality": "low"},
        "status": "completed",
        "error_code": None,
        "estimated_cost": 4000,
        "cost": 3900,
        "platform_cost": 0,
        "file_ids": [str(FILE)],
        "created_at": "2026-12-21T10:00:00Z",
        "started_at": "2026-12-21T10:00:01Z",
        "finished_at": "2026-12-21T10:00:11Z",
    }
    return job | fields


async def test_biten_isin_sonucu_okunur() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == f"/internal/jobs/by-message/{MESSAGE}"
        return httpx2.Response(200, json=_job())

    job = await _client(httpx2.MockTransport(handler)).by_message(MESSAGE)

    assert job == MediaJob(
        "completed", None, (FILE,), datetime(2026, 12, 21, 10, 0, 11, tzinfo=UTC)
    )


async def test_hata_veren_isin_kodu_okunur() -> None:
    body = _job(status="failed", error_code="rejected", file_ids=[])
    transport = httpx2.MockTransport(lambda _: httpx2.Response(200, json=body))

    job = await _client(transport).by_message(MESSAGE)

    assert job is not None
    assert (job.status, job.error_code, job.file_ids) == ("failed", "rejected", ())


async def test_acilmamis_is_bos_doner() -> None:
    transport = httpx2.MockTransport(lambda _: httpx2.Response(404, json={"code": "not_found"}))

    assert await _client(transport).by_message(MESSAGE) is None


@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(503, json={"code": "service_unavailable"}),
        httpx2.Response(403, json={"code": "forbidden"}),
        httpx2.Response(200, json={"status": "bilinmiyor"}),
    ],
)
async def test_cevap_alinamazsa_hata_verir(response: httpx2.Response) -> None:
    transport = httpx2.MockTransport(lambda _: response)

    with pytest.raises(MediaJobsUnavailableError):
        await _client(transport).by_message(MESSAGE)
