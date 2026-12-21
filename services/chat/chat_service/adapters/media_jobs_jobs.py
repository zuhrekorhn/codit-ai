"""media-jobs'tan görsel işinin durumu (getJobByMessage, ports/media_jobs.py).

Sözleşmesi contracts/openapi/media-jobs.yaml.
"""

import logging
import uuid
from datetime import datetime

from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError
from pydantic import BaseModel, ValidationError

from chat_service.ports.media_conversations import MediaJobsUnavailableError
from chat_service.ports.media_jobs import JobStatus, MediaJob

logger = logging.getLogger(__name__)


class _Job(BaseModel):
    status: JobStatus
    error_code: str | None
    file_ids: tuple[uuid.UUID, ...]
    finished_at: datetime | None


class HttpMediaJobs:
    def __init__(self, client: ServiceClient) -> None:
        self._client = client

    async def by_message(self, message_id: uuid.UUID) -> MediaJob | None:
        try:
            response = await self._client.get(f"/internal/jobs/by-message/{message_id}")
        except (ServiceUnavailableError, ServiceTokenError):
            raise MediaJobsUnavailableError from None
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            # Yetki ya da sözleşme hatası ayarla düzelir. Bekçi bir sonraki turda yine sorar.
            logger.error("media.job_refused", extra={"status": response.status_code})
            raise MediaJobsUnavailableError
        try:
            job = _Job.model_validate_json(response.content)
        except ValidationError:
            logger.error("media.job_invalid")
            raise MediaJobsUnavailableError from None
        return MediaJob(job.status, job.error_code, job.file_ids, job.finished_at)
