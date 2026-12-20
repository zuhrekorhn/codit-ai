"""Servislerin çağırdığı rezerv uçları. Sözleşmesi contracts/openapi/billing.yaml."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Any, Self

from codit_platform.auth import calling_service
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator

from billing_service.application.reserve_credit import ReserveCredit
from billing_service.domain.credits import WorkspaceClosedError
from billing_service.domain.daily_spending import SpendingRefusedError
from billing_service.domain.reservation import (
    InsufficientCreditError,
    MediaKind,
    ReservationCancelledError,
    ReservationConflictError,
    ReservationRequest,
    ReservationSource,
)

REFUSED: dict[int | str, dict[str, Any]] = {
    402: {"description": "Kredi yetmiyor."},
    409: {"description": "Rezerv iptal edilmiş, istek farklı ya da çalışma alanı kapatılmış."},
    429: {"description": "Günlük harcama freninde yer yok."},
}

CallingService = Annotated[str, Depends(calling_service("chat", "media-jobs"))]
_SOURCES: dict[str, ReservationSource] = {"chat": "chat", "media-jobs": "media"}

_PROBLEMS: dict[type[Exception], str] = {
    ReservationCancelledError: "reservation_cancelled",
    ReservationConflictError: "reservation_conflict",
    WorkspaceClosedError: "workspace_closed",
}


@contextmanager
def _problems() -> Iterator[None]:
    try:
        yield
    except InsufficientCreditError as error:
        amounts = {"available_cost": error.available_cost, "required_cost": error.required_cost}
        raise ProblemError(402, "insufficient_credit", extra=amounts) from None
    except SpendingRefusedError as error:
        headers = {} if error.retry_after is None else {"Retry-After": str(error.retry_after)}
        extra = {"available_cost": error.available_cost}
        raise ProblemError(429, error.code, extra=extra, headers=headers) from None
    except tuple(_PROBLEMS) as error:
        raise ProblemError(409, _PROBLEMS[type(error)]) from None


class ReservationRequestBody(BaseModel):
    source: ReservationSource
    ref_id: uuid.UUID
    workspace_id: uuid.UUID | None
    trial_session_id: uuid.UUID | None
    kind: MediaKind | None
    # strict: 1.0 ya da "1" sayı sayılmaz. En fazla 1.000 dolar.
    estimated_cost: Annotated[
        int, Field(strict=True, ge=0, le=100_000_000_000, json_schema_extra={"format": "int64"})
    ]
    max_duration_seconds: Annotated[int, Field(strict=True, ge=1, le=3600)]

    @model_validator(mode="after")
    def _member_or_guest(self) -> Self:
        if (self.workspace_id is None) == (self.trial_session_id is None):
            raise ValueError("exactly one of workspace_id and trial_session_id must be set")
        if self.trial_session_id is not None and self.source != "chat":
            raise ValueError("a guest can only reserve a chat answer")
        return self

    @model_validator(mode="after")
    def _kind_fits_source(self) -> Self:
        if (self.source == "media") != (self.kind is not None):
            raise ValueError("kind must be set only for media")
        return self


class CancelReservationBody(BaseModel):
    source: ReservationSource
    ref_id: uuid.UUID


class ReservationBody(BaseModel):
    reservation_id: uuid.UUID | None
    expires_at: datetime


def _check_source(caller: str, source: ReservationSource) -> None:
    """Bir servis diğerinin işine dokunamaz."""
    if _SOURCES[caller] != source:
        raise ProblemError(403, "forbidden")


def reservations_router(reserve: ReserveCredit) -> APIRouter:
    router = APIRouter(prefix="/internal/reservations", tags=["reservations"])

    @router.post("", operation_id="createReservation", responses=REFUSED)
    async def create_reservation(
        caller: CallingService, body: ReservationRequestBody
    ) -> ReservationBody:
        _check_source(caller, body.source)
        with _problems():
            opened = await reserve.open(ReservationRequest(**body.model_dump()))
        return ReservationBody(reservation_id=opened.id, expires_at=opened.expires_at)

    @router.post("/cancel", operation_id="cancelReservation", status_code=204)
    async def cancel_reservation(caller: CallingService, body: CancelReservationBody) -> None:
        _check_source(caller, body.source)
        await reserve.cancel(body.source, body.ref_id)

    return router
