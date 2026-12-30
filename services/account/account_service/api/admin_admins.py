"""Panelin yönetici uçları. Sözleşmesi contracts/openapi/account.yaml."""

import uuid
from typing import Annotated

from codit_platform.auth import User, current_admin
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel

from account_service.application.list_admins import ListAdmins
from account_service.application.remove_admin import RemoveAdmin
from account_service.domain.admin_change import (
    AdminChangeFailedError,
    AdminChangeInProgressError,
    SelfRemovalError,
)
from account_service.domain.block import Actor, ActorNotAdminError
from account_service.domain.listed_user import UserNotFoundError
from account_service.ports.user_directory import DirectoryUnavailableError


class AdminAccountBody(BaseModel):
    user_id: uuid.UUID | None
    display_name: str
    email: str | None
    has_phone: bool
    is_blocked: bool


class AdminAccountListBody(BaseModel):
    items: list[AdminAccountBody]


def admin_admins_router(list_admins: ListAdmins, remove_admin: RemoveAdmin) -> APIRouter:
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

    @router.delete(
        "/{user_id}",
        operation_id="adminRemoveAdmin",
        status_code=status.HTTP_204_NO_CONTENT,
        response_class=Response,
    )
    async def delete_admin(
        user_id: uuid.UUID, admin: Annotated[User, Depends(current_admin)]
    ) -> None:
        try:
            await remove_admin(Actor(admin.user_id, admin.roles), user_id)
        except SelfRemovalError:
            raise ProblemError(409, "cannot_remove_self") from None
        except AdminChangeInProgressError:
            raise ProblemError(409, "admin_change_in_progress") from None
        except ActorNotAdminError:
            raise ProblemError(403, "forbidden") from None
        except UserNotFoundError:
            raise ProblemError(404, "not_found") from None
        except AdminChangeFailedError:
            raise ProblemError(503, "service_unavailable") from None

    return router
