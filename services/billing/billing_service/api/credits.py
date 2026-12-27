"""Kalan kredi ve kredi hareketleri uçları. Sözleşmesi contracts/openapi/billing.yaml."""

import uuid
from datetime import datetime
from typing import Annotated, Any, Self

from codit_platform.auth import User, current_admin, current_user
from codit_platform.cursors import from_cursor, to_cursor
from codit_platform.day_range import DayRange, day_range
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from billing_service.application.view_credits import Balance, ViewCredits
from billing_service.domain.credit_entry import EntryFilter, EntryType, ListPosition, SpentOn
from billing_service.domain.credit_rate import CreditsPerUsd
from billing_service.domain.credits import CreditSource, WorkspaceClosedError

NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Çalışma alanı yok."}}

Millicredits = Annotated[int, Field(json_schema_extra={"format": "int64"})]


class NextExpiryBody(BaseModel):
    expires_at: datetime
    amount_millicredits: Millicredits


class CreditBalanceBody(BaseModel):
    available_millicredits: Millicredits
    reserved_millicredits: Millicredits
    credits_per_usd: CreditsPerUsd
    next_expiry: NextExpiryBody | None

    @classmethod
    def of(cls, balance: Balance) -> Self:
        credits_ = balance.credits
        expiring = credits_.next_to_expire
        return cls(
            available_millicredits=credits_.available,
            reserved_millicredits=credits_.reserved,
            credits_per_usd=balance.credits_per_usd,
            next_expiry=None
            if expiring is None or expiring.expires_at is None
            else NextExpiryBody(
                expires_at=expiring.expires_at, amount_millicredits=expiring.remaining
            ),
        )


class CreditEntryBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: EntryType
    amount_millicredits: Millicredits
    grant_id: uuid.UUID
    source: CreditSource
    remaining_millicredits: Millicredits | None
    spent_on: SpentOn | None
    note: str | None
    expires_at: datetime | None
    created_at: datetime


class CreditEntryListBody(BaseModel):
    items: list[CreditEntryBody]
    next_cursor: str | None


async def _own_workspace(
    workspace_id: uuid.UUID, user: Annotated[User, Depends(current_user)]
) -> uuid.UUID:
    # 403 dönseydi, başkasının çalışma alanının var olduğu anlaşılırdı.
    if workspace_id not in user.workspace_ids:
        raise ProblemError(404, "not_found")
    return workspace_id


def credits_router(view: ViewCredits) -> APIRouter:
    router = APIRouter(tags=["credits"])

    @router.get(
        "/v1/workspaces/{workspace_id}/credits", operation_id="getCredits", responses=NOT_FOUND
    )
    async def get_credits(
        workspace_id: Annotated[uuid.UUID, Depends(_own_workspace)],
    ) -> CreditBalanceBody:
        try:
            return CreditBalanceBody.of(await view.as_member(workspace_id))
        except WorkspaceClosedError:
            raise ProblemError(404, "not_found") from None

    return router


def admin_credits_router(view: ViewCredits) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/workspaces/{workspace_id}",
        tags=["admin"],
        dependencies=[Depends(current_admin)],
    )

    @router.get("/credits", operation_id="adminGetCredits")
    async def get_credits(workspace_id: uuid.UUID) -> CreditBalanceBody:
        return CreditBalanceBody.of(await view.as_admin(workspace_id))

    @router.get("/credit-entries", operation_id="adminListCreditEntries")
    async def list_entries(
        workspace_id: uuid.UUID,
        days: Annotated[DayRange, Depends(day_range)],
        types: Annotated[list[EntryType] | None, Query(alias="type")] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: str | None = None,
    ) -> CreditEntryListBody:
        after = None if cursor is None else from_cursor("created", cursor, _position)
        wanted = EntryFilter(frozenset(types or ()), days.since, days.until)
        page = await view.entries(workspace_id, wanted, after=after, limit=limit)
        return CreditEntryListBody(
            items=[CreditEntryBody.model_validate(item) for item in page.items],
            next_cursor=None if page.next_after is None else _to_cursor(page.next_after),
        )

    return router


def _to_cursor(position: ListPosition) -> str:
    return to_cursor("created", f"{position.created_at.isoformat()}|{position.id}")


def _position(value: str) -> ListPosition:
    created_at, _, id_ = value.partition("|")
    position = ListPosition(datetime.fromisoformat(created_at), uuid.UUID(id_))
    if position.created_at.tzinfo is None:
        raise ValueError
    return position
