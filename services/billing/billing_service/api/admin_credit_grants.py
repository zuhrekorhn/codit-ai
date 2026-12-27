"""Elle kredi verme ve geri alma uçları. Sözleşmesi contracts/openapi/billing.yaml."""

import hashlib
import json
import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Annotated, Any

from codit_platform.auth import current_admin
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Header
from pydantic import AfterValidator, AwareDatetime, BaseModel, Field, field_validator

from billing_service.api.actor import CurrentActor
from billing_service.api.credits import CreditEntryBody
from billing_service.application.manage_credits import ManageCredits
from billing_service.domain.credit_rate import CreditRateChangedError, CreditsPerUsd
from billing_service.domain.credits import (
    GrantNotFoundError,
    GrantNotRevocableError,
    NothingToRevokeError,
    WorkspaceClosedError,
)
from billing_service.domain.manual_credit import (
    ExpiryInPastError,
    IdempotencyKeyReusedError,
    NewCredit,
    RequestKey,
)

NOT_GRANTED: dict[int | str, dict[str, Any]] = {
    409: {"description": "Çalışma alanı kapatılmış ya da kredi oranı değişmiş."}
}
NOT_REVOCABLE: dict[int | str, dict[str, Any]] = {
    404: {"description": "Kredi girişi yok."},
    409: {"description": "Kredi geri alınamaz ya da geri alınacak kredi kalmamış."},
}
# PostgreSQL, Python'un okuyamadığı 10000 yılını da saklar.
LATEST_EXPIRY = datetime(2100, 1, 1, tzinfo=UTC)

_PROBLEMS: dict[type[Exception], tuple[int, str]] = {
    WorkspaceClosedError: (409, "workspace_closed"),
    CreditRateChangedError: (409, "credit_rate_changed"),
    IdempotencyKeyReusedError: (422, "idempotency_key_reused"),
    GrantNotFoundError: (404, "not_found"),
    GrantNotRevocableError: (409, "grant_not_revocable"),
    NothingToRevokeError: (409, "nothing_to_revoke"),
}


@contextmanager
def _problems() -> Iterator[None]:
    try:
        yield
    except ExpiryInPastError:
        errors = [{"field": "expires_at", "code": "invalid"}]
        raise ProblemError(422, "validation_failed", extra={"errors": errors}) from None
    except tuple(_PROBLEMS) as error:
        raise ProblemError(*_PROBLEMS[type(error)]) from None


def _without_nul(value: str) -> str:
    # PostgreSQL metin sütununa bu karakteri yazmaz.
    if "\x00" in value:
        raise ValueError("note must not contain NUL")
    return value


Note = Annotated[str, Field(min_length=1, max_length=500), AfterValidator(_without_nul)]


class GrantCreditsBody(BaseModel):
    # strict: 1.0 ya da "1" sayı sayılmaz.
    amount_millicredits: Annotated[
        int, Field(strict=True, ge=1, le=10_000_000, json_schema_extra={"format": "int64"})
    ]
    credits_per_usd: CreditsPerUsd
    note: Note
    expires_at: AwareDatetime | None = None

    @field_validator("expires_at", mode="before")
    @classmethod
    def _is_iso_date(cls, value: object) -> object:
        # Pydantic sayıyı da tarih sayar (1970'ten beri geçen saniye), sözleşme ISO yazısı ister.
        if value is None or (isinstance(value, str) and re.match(r"\d{4}-\d{2}-\d{2}", value)):
            return value
        raise ValueError("expires_at must be an ISO 8601 date-time")

    @field_validator("expires_at")
    @classmethod
    def _not_too_late(cls, value: datetime | None) -> datetime | None:
        if value is not None and value >= LATEST_EXPIRY:
            raise ValueError("expires_at is too far in the future")
        return value


class RevokeGrantBody(BaseModel):
    note: Note


def admin_credit_grants_router(credits_: ManageCredits) -> APIRouter:
    router = APIRouter(prefix="/v1/admin", tags=["admin"], dependencies=[Depends(current_admin)])

    @router.post(
        "/workspaces/{workspace_id}/credit-grants",
        operation_id="adminGrantCredits",
        status_code=201,
        responses=NOT_GRANTED,
    )
    async def grant_credits(
        actor: CurrentActor,
        workspace_id: uuid.UUID,
        idempotency_key: Annotated[uuid.UUID, Header()],
        body: GrantCreditsBody,
    ) -> CreditEntryBody:
        request = _request_key(idempotency_key, workspace_id, body)
        credit = NewCredit(
            workspace_id,
            body.amount_millicredits,
            body.credits_per_usd,
            body.note,
            expires_at=body.expires_at,
        )
        with _problems():
            entry = await credits_.grant(actor, request, credit)
        return CreditEntryBody.model_validate(entry)

    @router.post(
        "/billing/credit-grants/{grant_id}/revoke",
        operation_id="adminRevokeGrant",
        responses=NOT_REVOCABLE,
    )
    async def revoke_grant(
        actor: CurrentActor, grant_id: uuid.UUID, body: RevokeGrantBody
    ) -> CreditEntryBody:
        with _problems():
            entry = await credits_.revoke(actor, grant_id, body.note)
        return CreditEntryBody.model_validate(entry)

    return router


def _request_key(key: uuid.UUID, workspace_id: uuid.UUID, body: GrantCreditsBody) -> RequestKey:
    """Aynı anahtarın aynı istekle gelip gelmediği bu hash'le anlaşılır (README, 3. bölüm)."""
    path = "/v1/admin/workspaces/{workspace_id}/credit-grants"
    request = ["POST", path, [str(workspace_id)], body.model_dump(mode="json")]
    return RequestKey(key, hashlib.sha256(json.dumps(request).encode()).digest())
