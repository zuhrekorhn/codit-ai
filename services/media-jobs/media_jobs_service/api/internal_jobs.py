"""chat'in çağırdığı iş uçları. Sözleşmesi contracts/openapi/media-jobs.yaml."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from codit_platform.auth import calling_service
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Response

from media_jobs_service.api.schemas import CancelJobBody, JobBody, JobRequestBody
from media_jobs_service.application.cancel_job import CancelJob
from media_jobs_service.application.create_job import CreateJob
from media_jobs_service.application.errors import (
    JobCancelledError,
    JobConflictError,
    JobNotFoundError,
    JobStartedError,
)
from media_jobs_service.application.read_job import ReadJob
from media_jobs_service.ports.media_costs import ModelNotAvailableError
from media_jobs_service.ports.reservations import CreditRefusedError, WorkspaceClosedError
from media_jobs_service.ports.unavailable import UnavailableError

REFUSED: dict[int | str, dict[str, Any]] = {
    200: {"model": JobBody, "description": "Aynı istek için iş daha önce açılmıştı."},
    402: {"description": "Kredi yetmiyor."},
    409: {"description": "job_conflict, job_cancelled ya da workspace_closed."},
    422: {"description": "Alanlar geçersiz ya da model kullanılamıyor."},
    429: {"description": "Günlük harcama freninde yer yok."},
}


@contextmanager
def _problems() -> Iterator[None]:
    try:
        yield
    except CreditRefusedError as error:
        # billing'in kodu ve alanları aynen döner (media-jobs.yaml, createJob).
        headers = {} if error.retry_after is None else {"Retry-After": error.retry_after}
        raise ProblemError(error.status, error.code, extra=error.fields, headers=headers) from None
    except WorkspaceClosedError:
        raise ProblemError(409, "workspace_closed") from None
    except JobConflictError:
        raise ProblemError(409, "job_conflict") from None
    except JobCancelledError:
        raise ProblemError(409, "job_cancelled") from None
    except JobStartedError:
        raise ProblemError(409, "job_started") from None
    except ModelNotAvailableError:
        raise ProblemError(422, "model_not_available") from None
    except JobNotFoundError:
        raise ProblemError(404, "not_found") from None
    except UnavailableError:
        # Hangi bağımlılığın cevap vermediği iç ayrıntıdır, log'a yazıldı.
        raise ProblemError(503, "service_unavailable") from None


def internal_jobs_router(
    create_job: CreateJob, read_job: ReadJob, cancel_job: CancelJob
) -> APIRouter:
    router = APIRouter(
        prefix="/internal/jobs",
        tags=["jobs"],
        dependencies=[Depends(calling_service("chat"))],
    )

    @router.post("", operation_id="createJob", status_code=201, responses=REFUSED)
    async def create(body: JobRequestBody, response: Response) -> JobBody:
        with _problems():
            created = await create_job(body.request())
        if not created.created:
            response.status_code = 200
        return JobBody.of(created.view)

    @router.post(
        "/cancel",
        operation_id="cancelJob",
        status_code=204,
        responses={409: {"description": "İş başladı (job_started)."}},
    )
    async def cancel(body: CancelJobBody) -> None:
        with _problems():
            await cancel_job(body.message_id)

    @router.get("/by-message/{message_id}", operation_id="getJobByMessage")
    async def by_message(message_id: uuid.UUID) -> JobBody:
        with _problems():
            return JobBody.of(await read_job.by_message(message_id))

    return router
