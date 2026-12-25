"""/internal/media uçları, yalnızca media-jobs çağırır. Sözleşmesi contracts/openapi/model.yaml."""

import logging
import uuid
from typing import Annotated, Literal, Self

from codit_platform.auth import calling_service
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from model_service.application.estimate_media import EstimateMedia
from model_service.application.report_media_key import ReportMediaKey
from model_service.domain.image_options import ImageAspect, ImageQuality
from model_service.domain.managed_model import PriceUnit
from model_service.domain.media_cost import MAX_PROMPT_BYTES, MediaCost, MediaNotAvailableError

logger = logging.getLogger(__name__)
_Int64 = Annotated[int, Field(json_schema_extra={"format": "int64"})]


class ImageOptionsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    aspect: ImageAspect
    quality: ImageQuality


class MediaCostRequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["image"]
    # Zorunludur, kuraldaki model isteniyorsa açıkça null yazılır.
    model_id: uuid.UUID | None
    options: ImageOptionsBody
    # Gönderilmezse en uzun metin sayılır. null gönderilemez.
    prompt_bytes: int = Field(default=MAX_PROMPT_BYTES, ge=1, le=MAX_PROMPT_BYTES)
    # Aynı sohbetin görselleri aynı anahtarla gider. Kullanıcıya gösterilen tahminde yoktur.
    conversation_id: uuid.UUID | None = None


class MediaKeyFailureBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key_id: uuid.UUID
    gateway_model_name: str = Field(min_length=1)
    status: Literal[401, 402, 403, 404]


class MediaCostBody(BaseModel):
    model_id: uuid.UUID
    gateway_model_name: str
    key_id: uuid.UUID | None
    kind: Literal["image"]
    options: ImageOptionsBody
    size: str
    width: int
    height: int
    pricing: Literal["token", "unit"]
    input_per_mtok: _Int64 | None
    output_per_mtok: _Int64 | None
    unit: Literal["image"] | None
    unit_price: _Int64 | None
    expected_output_tokens: int | None
    measured: bool
    estimated_input_tokens: int | None
    typical_input_tokens: int | None
    estimated_cost: _Int64
    typical_cost: _Int64

    @classmethod
    def of(cls, cost: MediaCost) -> Self:
        option, price = cost.option, cost.price
        unit: PriceUnit | None = price.unit
        return cls(
            model_id=cost.model_id,
            gateway_model_name=cost.gateway_model_name,
            key_id=cost.key_id,
            kind="image",
            options=ImageOptionsBody(aspect=option.aspect, quality=option.quality),
            size=option.size,
            width=option.width,
            height=option.height,
            pricing="token" if unit is None else "unit",
            input_per_mtok=price.input_per_mtok,
            output_per_mtok=price.output_per_mtok,
            unit=None if unit is None else "image",
            unit_price=price.unit_price,
            expected_output_tokens=option.expected_output_tokens,
            measured=option.measured,
            estimated_input_tokens=cost.estimated_input_tokens,
            typical_input_tokens=cost.typical_input_tokens,
            estimated_cost=cost.estimated_cost,
            typical_cost=cost.typical_cost,
        )


def media_router(estimate_media: EstimateMedia, report_key: ReportMediaKey) -> APIRouter:
    router = APIRouter(
        prefix="/internal/media",
        tags=["media"],
        dependencies=[Depends(calling_service("media-jobs"))],
    )

    @router.post("/estimate", operation_id="estimateMediaCost")
    async def estimate(body: MediaCostRequestBody) -> MediaCostBody:
        try:
            cost = await estimate_media(
                body.model_id,
                body.options.aspect,
                body.options.quality,
                body.prompt_bytes,
                body.conversation_id,
            )
        except MediaNotAvailableError as error:
            # Kullanıcıya neden söylenmez. Admin'in düzeltmesi gerekebilir, log bunun için.
            extra = {"reason": error.reason, "model_id": str(body.model_id)}
            logger.warning("media.model_not_available", extra=extra)
            raise ProblemError(422, "model_not_available") from None
        return MediaCostBody.of(cost)

    @router.post("/key-failures", operation_id="reportMediaKeyFailure", status_code=204)
    async def key_failure(body: MediaKeyFailureBody) -> None:
        await report_key(body.key_id, body.gateway_model_name, body.status)

    return router
