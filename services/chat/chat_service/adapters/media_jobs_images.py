"""media-jobs'ta görsel işini açan, başlatan ve iptal eden istemci (ports/image_jobs.py).

Sözleşmesi contracts/openapi/media-jobs.yaml (createJob, startJob, cancelJob). Üç uçta da
tekrar güvenlidir: aynı gövdeyle gelen createJob var olan işi döner, başlamış iş ikinci kez
başlatılmaz, iptal de tekrarlanabilir. Bu yüzden ServiceClient'ın tekrarları açık.
"""

import logging
import uuid
from typing import Any

import httpx2
from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError
from pydantic import BaseModel, ValidationError

from chat_service.ports.credits import (
    InsufficientCreditError,
    SpendingLimitedError,
    WorkspaceClosedError,
)
from chat_service.ports.image_jobs import (
    CancelOutcome,
    ImageJobRefusedError,
    ImageJobRequest,
    ImageModelNotAvailableError,
    OpenedImageJob,
    StartOutcome,
)
from chat_service.ports.media_conversations import MediaJobsUnavailableError
from chat_service.ports.media_jobs import JobStatus

logger = logging.getLogger(__name__)

PATH = "/internal/jobs"
_REFUSED_JOB = frozenset({"job_conflict", "job_cancelled"})


class _Job(BaseModel):
    id: uuid.UUID
    model_id: uuid.UUID
    status: JobStatus
    error_code: str | None


class HttpImageJobs:
    """client chat'in servis token'ını taşıyan ServiceClient olmalıdır.

    createJob 25 saniyeye kadar sürebildiği için okuma süresi 30 saniye olmalıdır.
    """

    def __init__(self, client: ServiceClient) -> None:
        self._client = client

    async def create(self, request: ImageJobRequest) -> OpenedImageJob:
        body = {
            "message_id": str(request.message_id),
            "conversation_id": str(request.conversation_id),
            "workspace_id": str(request.workspace_id),
            "user_id": str(request.user_id),
            "model_id": None if request.model_id is None else str(request.model_id),
            "kind": "image",
            "options": {"aspect": request.options.aspect, "quality": request.options.quality},
            "prompt_bytes": request.prompt_bytes,
        }
        response = await self._post(PATH, body)
        if response.status_code not in (200, 201):
            raise _refusal(response)
        try:
            job = _Job.model_validate_json(response.content)
        except ValidationError:
            logger.error("media.create_job_invalid")
            raise MediaJobsUnavailableError from None
        return OpenedImageJob(job.id, job.model_id, job.status, job.error_code)

    async def start(self, message_id: uuid.UUID, prompt: str) -> StartOutcome:
        response = await self._post(
            f"{PATH}/start", {"message_id": str(message_id), "prompt": prompt}
        )
        if response.status_code in (200, 202):
            return "started"
        if response.status_code == 404:
            return "missing"
        if response.status_code == 409 and _code(response) == "job_closed":
            return "closed"
        # 422 de buraya düşer. chat metni media-jobs'un kurallarıyla önceden denetler.
        # Log'a yalnızca durum yazılır, metin yazılmaz.
        logger.error("media.start_job_refused", extra={"status": response.status_code})
        raise MediaJobsUnavailableError

    async def cancel(self, message_id: uuid.UUID) -> CancelOutcome:
        response = await self._post(f"{PATH}/cancel", {"message_id": str(message_id)})
        if response.status_code == 204:
            return "cancelled"
        if response.status_code == 409 and _code(response) == "job_started":
            return "started"
        logger.error("media.cancel_job_refused", extra={"status": response.status_code})
        raise MediaJobsUnavailableError

    async def _post(self, path: str, body: dict[str, Any]) -> httpx2.Response:
        try:
            return await self._client.post(path, json=body)
        except ServiceTokenError:
            logger.error("media.token_refused")
            raise MediaJobsUnavailableError from None
        except ServiceUnavailableError:
            raise MediaJobsUnavailableError from None


def _refusal(response: httpx2.Response) -> Exception:
    status = response.status_code
    problem = _problem(response)
    code = problem.get("code")
    if status == 402 and code == "insufficient_credit":
        return InsufficientCreditError(_int(problem.get("available_cost")))
    if status == 429 and isinstance(code, str):
        retry_after = response.headers.get("retry-after")
        return SpendingLimitedError(code, _int(problem.get("available_cost")), retry_after)
    if status == 409 and code == "workspace_closed":
        return WorkspaceClosedError()
    if status == 409 and code in _REFUSED_JOB:
        return ImageJobRefusedError(str(code))
    if status == 422 and code == "model_not_available":
        return ImageModelNotAvailableError()
    # Yetki ya da kod hatası. Kullanıcı bunu düzeltemez, ona 503 döner.
    logger.error("media.create_job_refused", extra={"status": status, "code": code})
    return MediaJobsUnavailableError()


def _problem(response: httpx2.Response) -> dict[str, Any]:
    """4xx cevabın problem gövdesi. Okunamıyorsa boş."""
    if not 400 <= response.status_code < 500:
        return {}
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _code(response: httpx2.Response) -> object:
    return _problem(response).get("code")


def _int(value: object) -> int:
    return value if isinstance(value, int) and value >= 0 else 0
