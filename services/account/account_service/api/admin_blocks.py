"""Üyeyi engelleme uçları. Sözleşmesi contracts/openapi/account.yaml."""

import uuid
from collections.abc import Awaitable
from datetime import datetime
from typing import Annotated, Self

from codit_platform.auth import User, current_admin
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from account_service.application.block_user import BlockUser
from account_service.domain.block import (
    AccountDeletedError,
    Actor,
    ActorBlockedError,
    ActorNotAdminError,
    BlockReason,
    BlockState,
    SelfBlockError,
    UserIsAdminError,
)
from account_service.domain.listed_user import UserNotFoundError


class BlockRequest(BaseModel):
    reason: BlockReason


class AdminUserBlockBody(BaseModel):
    blocked_at: datetime | None
    is_applied: bool

    @classmethod
    def of(cls, state: BlockState) -> Self:
        return cls(blocked_at=state.blocked_at, is_applied=state.is_applied)


def admin_blocks_router(block_user: BlockUser) -> APIRouter:
    router = APIRouter(prefix="/v1/admin/users", tags=["admin"])

    @router.put("/{user_id}/block", operation_id="adminBlockUser")
    async def block(
        user_id: uuid.UUID, body: BlockRequest, admin: Annotated[User, Depends(current_admin)]
    ) -> AdminUserBlockBody:
        return await _answer(block_user.block(_actor(admin), user_id, body.reason))

    @router.delete("/{user_id}/block", operation_id="adminUnblockUser")
    async def unblock(
        user_id: uuid.UUID, admin: Annotated[User, Depends(current_admin)]
    ) -> AdminUserBlockBody:
        return await _answer(block_user.unblock(_actor(admin), user_id))

    return router


def _actor(admin: User) -> Actor:
    return Actor(admin.user_id, admin.roles)


async def _answer(change: Awaitable[BlockState]) -> AdminUserBlockBody:
    try:
        return AdminUserBlockBody.of(await change)
    except UserNotFoundError as error:
        raise ProblemError(404, "not_found") from error
    except AccountDeletedError as error:
        raise ProblemError(409, "account_deleted") from error
    except (ActorBlockedError, ActorNotAdminError) as error:
        raise ProblemError(403, "forbidden") from error
    except SelfBlockError as error:
        raise ProblemError(409, "cannot_block_self") from error
    except UserIsAdminError as error:
        raise ProblemError(409, "user_is_admin") from error
