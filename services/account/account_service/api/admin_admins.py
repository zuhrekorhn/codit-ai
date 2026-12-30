"""Panelin yönetici uçları. Sözleşmesi contracts/openapi/account.yaml."""

import uuid

from codit_platform.auth import current_admin
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from account_service.application.list_admins import ListAdmins
from account_service.ports.user_directory import DirectoryUnavailableError


class AdminAccountBody(BaseModel):
    user_id: uuid.UUID | None
    display_name: str
    email: str | None
    has_phone: bool
    is_blocked: bool


class AdminAccountListBody(BaseModel):
    items: list[AdminAccountBody]


def admin_admins_router(list_admins: ListAdmins) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/account/admins", tags=["admin"], dependencies=[Depends(current_admin)]
    )

    @router.get("", operation_id="adminListAdmins")
    async def get_admins() -> AdminAccountListBody:
        try:
            found = await list_admins()
        except DirectoryUnavailableError:
            raise ProblemError(503, "service_unavailable") from None
        return AdminAccountListBody(
            items=[
                AdminAccountBody(
                    user_id=admin.user_id,
                    display_name=admin.display_name,
                    email=admin.email,
                    has_phone=admin.has_phone,
                    is_blocked=admin.is_blocked,
                )
                for admin in found
            ]
        )

    return router
