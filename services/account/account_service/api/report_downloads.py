"""Kullanıcı raporunun indirildiğini yazan uç. Sözleşmesi contracts/openapi/account.yaml."""

from datetime import date
from typing import Annotated, Self

from codit_platform.auth import User, current_admin
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, model_validator

from account_service.domain.block import Actor
from account_service.ports.report_downloads import ReportDownloads


class ReportDownloadBody(BaseModel):
    # from, Python'da ayrılmış bir sözcüktür.
    first: Annotated[date, Field(alias="from")]
    last: Annotated[date, Field(alias="to")]

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.first > self.last:
            raise ValueError("from, to gününden sonra olamaz")
        return self


def report_downloads_router(downloads: ReportDownloads) -> APIRouter:
    router = APIRouter(prefix="/v1/admin/account", tags=["admin"])

    @router.post("/report-downloads", operation_id="adminRecordReportDownload", status_code=204)
    async def record(
        admin: Annotated[User, Depends(current_admin)], body: ReportDownloadBody
    ) -> None:
        await downloads.record(Actor(admin.user_id, admin.roles), body.first, body.last)

    return router
