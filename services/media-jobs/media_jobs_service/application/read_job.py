"""İşin son hali ve dosyaları (getJobByMessage, createJob'un cevabı)."""

import uuid
from dataclasses import dataclass

from media_jobs_service.application.errors import JobNotFoundError
from media_jobs_service.domain.job import Job
from media_jobs_service.ports.jobs import Cancelled, Jobs


@dataclass(frozen=True)
class JobView:
    job: Job
    # Yalnızca completed işte dolu (media-jobs.yaml, Job.file_ids).
    file_ids: list[uuid.UUID]


async def view(jobs: Jobs, job: Job) -> JobView:
    file_ids = await jobs.file_ids(job.id) if job.status == "completed" else []
    return JobView(job, file_ids)


class ReadJob:
    def __init__(self, jobs: Jobs) -> None:
        self._jobs = jobs

    async def by_message(self, message_id: uuid.UUID) -> JobView:
        found = await self._jobs.find(message_id)
        if found is None or isinstance(found, Cancelled):
            raise JobNotFoundError
        return await view(self._jobs, found)
