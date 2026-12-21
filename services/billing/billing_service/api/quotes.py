"""media-jobs'un çağırdığı kredi çevirisi ucu. Sözleşmesi contracts/openapi/billing.yaml."""

from typing import Annotated

from codit_platform.auth import calling_service
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from billing_service.application.quote_cost import quote_cost

# Sözleşmedeki üst sınır. Bir görselin tutarı bunun çok altında kalır.
MAX_COST = 100_000_000_000


Int64 = {"format": "int64"}


class QuoteRequest(BaseModel):
    estimated_cost: Annotated[int, Field(strict=True, ge=0, le=MAX_COST, json_schema_extra=Int64)]


class QuoteBody(BaseModel):
    estimated_millicredits: Annotated[int, Field(json_schema_extra=Int64)]


def quotes_router() -> APIRouter:
    router = APIRouter(dependencies=[Depends(calling_service("media-jobs"))])

    @router.post("/internal/quotes", operation_id="quoteCost")
    async def quote(request: QuoteRequest) -> QuoteBody:
        return QuoteBody(estimated_millicredits=quote_cost(request.estimated_cost))

    return router
