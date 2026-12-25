"""Görsel oluşturmadan önce yaklaşık kredi (estimateMedia, contracts/openapi/media-jobs.yaml)."""

import uuid
from typing import Annotated, Literal

from codit_platform.auth import User, current_user
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from media_jobs_service.api.schemas import ImageOptionsBody, Int64
from media_jobs_service.application.estimate_media import EstimateMedia
from media_jobs_service.ports.media_costs import ModelNotAvailableError
from media_jobs_service.ports.unavailable import UnavailableError


class MediaEstimateBody(BaseModel):
    model_id: uuid.UUID
    kind: Literal["image"]
    options: ImageOptionsBody
    estimated_cost: Int64
    estimated_millicredits: Int64
    max_reserved_cost: Int64
    max_reserved_millicredits: Int64


def estimates_router(estimate: EstimateMedia) -> APIRouter:
    router = APIRouter(prefix="/v1/workspaces/{workspace_id}/media", tags=["media"])

    @router.get("/estimate", operation_id="estimateMedia")
    async def media_estimate(
        workspace_id: uuid.UUID,
        user: Annotated[User, Depends(current_user)],
        kind: Literal["image"],
        aspect: Literal["square", "landscape", "portrait", "wide", "tall"],
        quality: Literal["low", "medium"],
        model_id: Annotated[uuid.UUID | None, Query()] = None,
    ) -> MediaEstimateBody:
        # Tutar çalışma alanına bağlı değil, ama başkasının çalışma alanı var gibi görünmesin.
        if workspace_id not in user.workspace_ids:
            raise ProblemError(404, "not_found")
        try:
            found = await estimate(model_id, aspect, quality)
        except ModelNotAvailableError:
            raise ProblemError(422, "model_not_available") from None
        except UnavailableError:
            raise ProblemError(503, "service_unavailable") from None
        return MediaEstimateBody(
            model_id=found.model_id,
            kind=kind,
            options=ImageOptionsBody(aspect=aspect, quality=quality),
            estimated_cost=found.estimated_cost,
            estimated_millicredits=found.estimated_millicredits,
            max_reserved_cost=found.max_reserved_cost,
            max_reserved_millicredits=found.max_reserved_millicredits,
        )

    return router
