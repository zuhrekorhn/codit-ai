"""Yöneticinin şikâyet uçları. Sözleşmesi contracts/openapi/chat.yaml."""

import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from codit_platform.auth import User, current_admin
from codit_platform.cursors import from_cursor, to_cursor
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from chat_service.application.browse_reports import BrowseReports
from chat_service.domain.report import (
    ReportNotFoundError,
    ReportPosition,
    ReportReason,
    Reviewer,
    StoredReport,
)


class AdminReportBody(BaseModel):
    message_id: uuid.UUID
    workspace_id: uuid.UUID
    model_id: uuid.UUID | None
    kind: Literal["text", "image"]
    reason: ReportReason
    note: str | None
    is_note_unreadable: bool
    created_at: datetime
    reviewed_at: datetime | None

    @classmethod
    def of(cls, stored: StoredReport) -> Self:
        return cls(
            message_id=stored.message_id,
            workspace_id=stored.workspace_id,
            model_id=stored.model_id,
            kind="image" if stored.is_image else "text",
            reason=stored.report.reason,
            note=stored.report.note,
            is_note_unreadable=stored.is_note_unreadable,
            created_at=stored.created_at,
            reviewed_at=stored.reviewed_at,
        )


class AdminReportListBody(BaseModel):
    items: list[AdminReportBody]
    next_cursor: str | None


class ReportCountBody(BaseModel):
    model_id: uuid.UUID | None
    reason: ReportReason
    count: int


class ReportCountListBody(BaseModel):
    items: list[ReportCountBody]


def admin_reports_router(reports: BrowseReports) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/chat", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("/reports", operation_id="adminListReports")
    async def list_reports(
        is_reviewed: bool | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: str | None = None,
    ) -> AdminReportListBody:
        after = None if cursor is None else from_cursor("reported", cursor, _position)
        page = await reports.page(is_reviewed=is_reviewed, after=after, limit=limit)
        return AdminReportListBody(
            items=[AdminReportBody.of(item) for item in page.items],
            next_cursor=None if page.next is None else _cursor(page.next),
        )

    @router.get("/report-counts", operation_id="adminCountReports")
    async def count_reports() -> ReportCountListBody:
        return ReportCountListBody(
            items=[
                ReportCountBody(model_id=one.model_id, reason=one.reason, count=one.count)
                for one in await reports.counts()
            ]
        )

    @router.put(
        "/reports/{message_id}/review",
        operation_id="adminReviewReport",
        status_code=204,
        responses={404: {"description": "Şikâyet yok."}},
    )
    async def review_report(
        message_id: uuid.UUID, admin: Annotated[User, Depends(current_admin)]
    ) -> None:
        try:
            await reports.review(Reviewer(admin.user_id, admin.roles), message_id)
        except ReportNotFoundError:
            raise ProblemError(404, "not_found") from None

    return router


def _cursor(position: ReportPosition) -> str:
    return to_cursor("reported", f"{position.created_at.isoformat()}|{position.message_id}")


def _position(value: str) -> ReportPosition:
    created_at, _, message_id = value.partition("|")
    position = ReportPosition(datetime.fromisoformat(created_at), uuid.UUID(message_id))
    if position.created_at.tzinfo is None:
        raise ValueError
    return position
