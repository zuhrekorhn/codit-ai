"""GET /v1/admin/known-models, yalnızca admin çağırır. Sözleşmesi contracts/openapi/model.yaml."""

import dataclasses
from datetime import date, datetime
from typing import Self
from uuid import UUID

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from model_service.api.admin_prices import PriceAmountsBody
from model_service.application.list_known_models import ListKnownModels
from model_service.domain.known_model import KnownKind, ListedModel
from model_service.domain.managed_model import Provider


class KnownModelBody(BaseModel):
    provider: Provider
    gateway_model_name: str
    kind: KnownKind | None
    is_available: bool
    is_supported: bool
    capabilities: list[str]
    max_input_tokens: int | None
    max_output_tokens: int | None
    price: PriceAmountsBody | None
    price_changes_at: datetime | None
    has_off_peak_price: bool
    closes_at: date | None
    successor: str | None
    catalog_model_id: UUID | None

    @classmethod
    def of(cls, listed: ListedModel) -> Self:
        fields = dataclasses.asdict(listed.known)
        return cls.model_validate(fields | {"catalog_model_id": listed.catalog_model_id})


class KnownModelListBody(BaseModel):
    items: list[KnownModelBody]
    prices_loaded_at: datetime | None


def admin_known_models_router(known_models: ListKnownModels) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/known-models", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("", operation_id="adminListKnownModels")
    async def list_known_models() -> KnownModelListBody:
        listed, loaded_at = await known_models()
        return KnownModelListBody(
            items=[KnownModelBody.of(model) for model in listed], prices_loaded_at=loaded_at
        )

    return router
