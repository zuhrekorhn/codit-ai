"""Panelin yönetici uçları. Sözleşmesi contracts/openapi/account.yaml."""

import uuid
from collections.abc import Awaitable
from dataclasses import dataclass
from typing import Annotated, Self

from codit_platform.auth import User, current_admin
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, StringConstraints

from account_service.application.add_admin import AddAdmin
from account_service.application.list_admins import ListAdmins
from account_service.application.remove_admin import RemoveAdmin
from account_service.application.reset_admin_phone import ResetAdminPhone
from account_service.domain.admin import Admin
from account_service.domain.admin_change import (
    AdminChangeFailedError,
    AdminChangeInProgressError,
    EmailNotVerifiedError,
    NotAnAdminError,
    SelfRemovalError,
    SelfResetError,
    UserBlockedError,
)
from account_service.domain.block import AccountDeletedError, Actor, ActorNotAdminError
from account_service.domain.listed_user import UserNotFoundError
from account_service.ports.user_directory import DirectoryUnavailableError


class AdminAccountBody(BaseModel):
    user_id: uuid.UUID | None
    display_name: str
    email: str | None
    has_phone: bool
    is_blocked: bool

    @classmethod
    def of(cls, admin: Admin) -> Self:
        return cls(
            user_id=admin.user_id,
            display_name=admin.display_name,
            email=admin.email,
            has_phone=admin.has_phone,
            is_blocked=admin.is_blocked,
        )


class AdminAccountListBody(BaseModel):
    items: list[AdminAccountBody]


class AddAdminRequest(BaseModel):
    email: Annotated[str, StringConstraints(min_length=3, max_length=254)]


@dataclass(frozen=True)
class AdminUseCases:
    list_admins: ListAdmins
    add: AddAdmin
    remove: RemoveAdmin
    reset_phone: ResetAdminPhone


_PROBLEMS: dict[type[Exception], tuple[int, str]] = {
    ActorNotAdminError: (403, "forbidden"),
    UserNotFoundError: (404, "not_found"),
    AccountDeletedError: (409, "account_deleted"),
    AdminChangeInProgressError: (409, "admin_change_in_progress"),
    EmailNotVerifiedError: (409, "email_not_verified"),
    NotAnAdminError: (409, "not_an_admin"),
    SelfRemovalError: (409, "cannot_remove_self"),
    SelfResetError: (409, "cannot_reset_self"),
    UserBlockedError: (409, "user_blocked"),
    AdminChangeFailedError: (503, "service_unavailable"),
    DirectoryUnavailableError: (503, "service_unavailable"),
}


def admin_admins_router(use_cases: AdminUseCases) -> APIRouter:
    router = APIRouter(
        prefix="/v1/admin/account/admins", tags=["admin"], dependencies=[Depends(current_admin)]
    )
    Caller = Annotated[User, Depends(current_admin)]  # noqa: N806 (tür takma adı)

    @router.get("", operation_id="adminListAdmins")
    async def get_admins() -> AdminAccountListBody:
        found = await _answer(use_cases.list_admins())
        return AdminAccountListBody(items=[AdminAccountBody.of(admin) for admin in found])

    @router.post(
        "",
        operation_id="adminAddAdmin",
        status_code=status.HTTP_201_CREATED,
        responses={200: {"model": AdminAccountBody}},
    )
    async def post_admin(
        body: AddAdminRequest, caller: Caller, response: Response
    ) -> AdminAccountBody:
        admin, is_new = await _answer(use_cases.add(_actor(caller), body.email))
        if not is_new:
            response.status_code = status.HTTP_200_OK
        return AdminAccountBody.of(admin)

    @router.delete(
        "/{user_id}",
        operation_id="adminRemoveAdmin",
        status_code=status.HTTP_204_NO_CONTENT,
        response_class=Response,
    )
    async def delete_admin(user_id: uuid.UUID, caller: Caller) -> None:
        await _answer(use_cases.remove(_actor(caller), user_id))

    @router.post(
        "/{user_id}/phone-reset",
        operation_id="adminResetAdminPhone",
        status_code=status.HTTP_204_NO_CONTENT,
        response_class=Response,
    )
    async def reset_phone(user_id: uuid.UUID, caller: Caller) -> None:
        await _answer(use_cases.reset_phone(_actor(caller), user_id))

    return router


def _actor(caller: User) -> Actor:
    return Actor(caller.user_id, caller.roles)


async def _answer[T](work: Awaitable[T]) -> T:
    try:
        return await work
    except tuple(_PROBLEMS) as error:
        raise ProblemError(*_PROBLEMS[type(error)]) from None
