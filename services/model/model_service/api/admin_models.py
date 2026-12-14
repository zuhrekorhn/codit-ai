"""/v1/admin/models uçları, yalnızca admin çağırır. Sözleşmesi contracts/openapi/model.yaml."""

import dataclasses
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal, Self

from codit_platform.auth import current_admin
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from model_service.application.manage_models import ManageModels
from model_service.domain.managed_model import (
    Gateway,
    ManagedModel,
    ModelNotFoundError,
    Price,
    PriceUnit,
    Provider,
)
from model_service.domain.selection import ModelKind, ModelStatus

NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Model yok."}}

# Sözleşmedeki int64, tutar 32 bite sığmayabilir.
Amount = Annotated[int, Field(json_schema_extra={"format": "int64"})]


class PriceAmountsBody(BaseModel):
    input_per_mtok: Amount | None
    output_per_mtok: Amount | None
    cache_read_per_mtok: Amount | None
    cache_write_per_mtok: Amount | None
    unit: PriceUnit | None
    unit_price: Amount | None


class PriceBody(PriceAmountsBody):
    id: uuid.UUID
    model_id: uuid.UUID
    valid_from: datetime
    state: Literal["past", "current", "scheduled"]
    created_by: uuid.UUID
    created_at: datetime

    @classmethod
    def of(cls, price: Price, state: Literal["past", "current", "scheduled"]) -> Self:
        return cls(
            **dataclasses.asdict(price.amounts),
            id=price.id,
            model_id=price.model_id,
            valid_from=price.valid_from,
            state=state,
            created_by=price.created_by,
            created_at=price.created_at,
        )


class AdminModelBody(BaseModel):
    id: uuid.UUID
    code: str
    display_name: str
    provider: Provider
    gateway: Gateway
    gateway_model_name: str
    kind: ModelKind
    capabilities: list[str]
    context_window: int | None
    max_output_tokens: int | None
    status: ModelStatus
    current_price: PriceBody
    used_in_rules: list[str]
    created_at: datetime
    updated_at: datetime
    activated_at: datetime | None
    deactivated_at: datetime | None

    @classmethod
    def of(cls, model: ManagedModel) -> Self:
        fields = {field.name: getattr(model, field.name) for field in dataclasses.fields(model)}
        return cls.model_validate(
            fields | {"current_price": PriceBody.of(model.current_price, "current")}
        )


class AdminModelListBody(BaseModel):
    items: list[AdminModelBody]


def admin_models_router(models: ManageModels) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/models", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("", operation_id="adminListModels")
    async def list_models(
        status: ModelStatus | None = None, kind: ModelKind | None = None
    ) -> AdminModelListBody:
        found = await models.all(status=status, kind=kind)
        return AdminModelListBody(items=[AdminModelBody.of(model) for model in found])

    @router.get("/{model_id}", operation_id="adminGetModel", responses=NOT_FOUND)
    async def get_model(model_id: uuid.UUID) -> AdminModelBody:
        try:
            return AdminModelBody.of(await models.one(model_id))
        except ModelNotFoundError:
            raise ProblemError(404, "not_found") from None

    return router
