"""İç uçların gövdeleri (contracts/openapi/media-jobs.yaml)."""

import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field

from media_jobs_service.application.read_job import JobView
from media_jobs_service.domain.job import ErrorCode, JobRequest, Status

Int64 = Annotated[int, Field(json_schema_extra={"format": "int64"})]


class ImageOptionsBody(BaseModel):
    """Yalnızca sabit değerler. Serbest metin taşımaz (common.yaml, ImageOptions)."""

    model_config = ConfigDict(extra="forbid")

    aspect: Literal["square", "landscape", "portrait", "wide", "tall"]
    quality: Literal["low", "medium"]


class JobRequestBody(BaseModel):
    message_id: uuid.UUID
    conversation_id: uuid.UUID
    workspace_id: uuid.UUID
    user_id: uuid.UUID
    # Zorunludur. Varsayılan görsel modeli isteniyorsa açıkça null yazılır.
    model_id: uuid.UUID | None
    kind: Literal["image"]
    options: ImageOptionsBody
    # strict: 1.0 ya da "1" sayı sayılmaz. En fazla 4.000 karakter x 4 bayt.
    prompt_bytes: Annotated[int, Field(strict=True, ge=1, le=16_000)]

    def request(self) -> JobRequest:
        return JobRequest(
            message_id=self.message_id,
            conversation_id=self.conversation_id,
            workspace_id=self.workspace_id,
            user_id=self.user_id,
            model_id=self.model_id,
            kind=self.kind,
            options=self.options.model_dump(),
            prompt_bytes=self.prompt_bytes,
        )


class CancelJobBody(BaseModel):
    message_id: uuid.UUID


class StartJobBody(BaseModel):
    """Metin yalnızca bu gövdede gelir. Doğrulama hatası girdiyi taşımaz, repr'de görünmez."""

    model_config = ConfigDict(hide_input_in_errors=True)

    message_id: uuid.UUID
    # Boş metin domain'de empty olur (domain/prompt.py). minLength burada denetlenseydi
    # sözleşmedeki kod yerine too_short dönerdi.
    prompt: str = Field(max_length=4000, repr=False)


class JobBody(BaseModel):
    id: uuid.UUID
    message_id: uuid.UUID
    conversation_id: uuid.UUID
    workspace_id: uuid.UUID
    model_id: uuid.UUID
    kind: Literal["image"]
    options: ImageOptionsBody
    status: Status
    error_code: ErrorCode | None
    estimated_cost: Int64
    cost: Int64 | None
    platform_cost: Int64 | None
    file_ids: list[uuid.UUID]
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @classmethod
    def of(cls, view: JobView) -> Self:
        job = view.job
        return cls(
            id=job.id,
            message_id=job.message_id,
            conversation_id=job.conversation_id,
            workspace_id=job.workspace_id,
            model_id=job.model_id,
            kind=job.kind,
            options=ImageOptionsBody.model_validate(job.options),
            status=job.status,
            error_code=job.error_code,
            estimated_cost=job.price.estimated_cost,
            cost=job.cost,
            platform_cost=job.platform_cost,
            file_ids=view.file_ids,
            created_at=job.created_at,
            started_at=job.started_at,
            finished_at=job.finished_at,
        )
