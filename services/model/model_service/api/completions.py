"""/internal/completions uçları, yalnızca chat çağırır. Sözleşmesi contracts/openapi/model.yaml."""

import logging
import uuid
from typing import Annotated, Literal

from codit_platform.auth import calling_service
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from model_service.application.estimate_completion import EstimateCompletion
from model_service.domain.selection import (
    ContextTooLongError,
    ModelNotAvailableError,
    RoutingUnavailableError,
    SelectionMode,
)

logger = logging.getLogger(__name__)


class TextPart(BaseModel):
    type: Literal["text"]
    text: str


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: list[TextPart]


class EstimateRequest(BaseModel):
    message_id: uuid.UUID
    selection_mode: SelectionMode
    requested_model_id: uuid.UUID | None
    messages: Annotated[list[HistoryMessage], Field(min_length=1)]

    @field_validator("requested_model_id")
    @classmethod
    def _only_in_manual(cls, value: uuid.UUID | None, info: ValidationInfo) -> uuid.UUID | None:
        mode = info.data.get("selection_mode")
        # mode yoksa kendisi geçersizdir, hata zaten o alana yazılır.
        if mode is not None and (mode == "manual") != (value is not None):
            raise ValueError("requested_model_id must be set only in manual mode")
        return value


class SelectionBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    selection_mode: SelectionMode
    requested_model_id: uuid.UUID | None
    primary_model_id: uuid.UUID
    fallback_model_id: uuid.UUID | None
    task_type: str | None
    classifier_version: str


class EstimateResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    estimated_cost: Annotated[int, Field(json_schema_extra={"format": "int64"})]
    max_output_tokens: int
    selection: SelectionBody


def completions_router(estimate_completion: EstimateCompletion) -> APIRouter:
    router = APIRouter(
        prefix="/internal/completions",
        tags=["completions"],
        dependencies=[Depends(calling_service("chat"))],
    )

    @router.post("/estimate", operation_id="estimateCompletion")
    async def estimate(body: EstimateRequest) -> EstimateResult:
        texts = ["".join(part.text for part in message.content) for message in body.messages]
        try:
            result = await estimate_completion(body.selection_mode, body.requested_model_id, texts)
        except ModelNotAvailableError:
            raise ProblemError(422, "model_not_available") from None
        except ContextTooLongError:
            raise ProblemError(422, "context_too_long") from None
        except RoutingUnavailableError:
            # Katalog eksik, bunu kullanıcı değil admin düzeltir. Log bu yüzden hata düzeyinde.
            logger.error("routing.unavailable", extra={"selection_mode": body.selection_mode})
            raise ProblemError(503, "service_unavailable") from None
        return EstimateResult.model_validate(result)

    return router
