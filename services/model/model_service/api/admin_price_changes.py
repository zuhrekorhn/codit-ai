"""/v1/admin/price-changes uçları. Sözleşmesi contracts/openapi/model.yaml."""

import dataclasses
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal, Self

from codit_platform.auth import current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from model_service.api.admin_common import CurrentActor, problems
from model_service.api.admin_prices import PriceAmountsBody
from model_service.domain.managed_model import Provider
from model_service.domain.price_change import PriceChange
from model_service.ports.price_decisions import PriceDecisions

RESPONSES: dict[int | str, dict[str, Any]] = {
    404: {"description": "Değişiklik yok."},
    409: {"description": "Değişiklik ekranda görünenden farklı ya da kapanmış."},
}


class PriceChangeBody(BaseModel):
    id: uuid.UUID
    model_id: uuid.UUID
    model_name: str
    provider: Provider
    status: Literal["waiting", "asking", "applied"]
    old_amounts: PriceAmountsBody
    new_amounts: PriceAmountsBody
    second_amounts: PriceAmountsBody | None
    version: int
    first_seen_at: datetime
    decided_at: datetime | None

    @classmethod
    def of(cls, change: PriceChange) -> Self:
        return cls.model_validate(dataclasses.asdict(change))


class UnlistedModelBody(BaseModel):
    model_id: uuid.UUID
    model_name: str


class PriceChangeListBody(BaseModel):
    items: list[PriceChangeBody]
    last_checked_at: datetime | None
    unlisted_models: list[UnlistedModelBody]


class VersionBody(BaseModel):
    version: Annotated[int, Field(strict=True, ge=1, le=2**31 - 1)]


def admin_price_changes_router(decisions: PriceDecisions) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/price-changes", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("", operation_id="adminListPriceChanges")
    async def list_changes() -> PriceChangeListBody:
        check = await decisions.last_check()
        return PriceChangeListBody(
            items=[PriceChangeBody.of(change) for change in await decisions.pending()],
            last_checked_at=None if check is None else check.checked_at,
            unlisted_models=[
                UnlistedModelBody(model_id=model_id, model_name=name)
                for model_id, name in ([] if check is None else check.unlisted)
            ],
        )

    @router.post(
        "/{change_id}/seen",
        operation_id="adminMarkPriceChangeSeen",
        status_code=204,
        responses=RESPONSES,
    )
    async def mark_seen(actor: CurrentActor, change_id: uuid.UUID, body: VersionBody) -> None:
        with problems():
            await decisions.mark_seen(actor, change_id, body.version)

    @router.post(
        "/{change_id}/apply",
        operation_id="adminApplyPriceChange",
        status_code=204,
        responses=RESPONSES,
    )
    async def apply(actor: CurrentActor, change_id: uuid.UUID, body: VersionBody) -> None:
        with problems():
            await decisions.apply(actor, change_id, body.version)

    @router.post(
        "/{change_id}/reject",
        operation_id="adminRejectPriceChange",
        status_code=204,
        responses=RESPONSES,
    )
    async def reject(actor: CurrentActor, change_id: uuid.UUID, body: VersionBody) -> None:
        with problems():
            await decisions.reject(actor, change_id, body.version)

    return router
