"""Kullanım senaryosu: yönetici başka bir yöneticinin yetkisini kaldırır (ADR 0012)."""

import uuid

from account_service.application.admin_changes import AdminChanges, is_admin
from account_service.domain.admin_change import (
    AdminChange,
    AdminChangeFailedError,
    ChangeOutcome,
    SelfRemovalError,
)
from account_service.domain.block import Actor
from account_service.domain.listed_user import ListedUser, UserNotFoundError
from account_service.ports.identities import IdentityDemotion, IdentityProviderUnavailableError
from account_service.ports.user_list import UserList


class RemoveAdmin:
    def __init__(
        self, users: UserList, identities: IdentityDemotion, changes: AdminChanges
    ) -> None:
        self._users = users
        self._identities = identities
        self._changes = changes

    async def __call__(self, actor: Actor, user_id: uuid.UUID) -> None:
        if user_id == actor.user_id:
            raise SelfRemovalError
        async with self._changes.begin(actor) as admins:
            user = await self._users.by_id(user_id)
            if user is None:
                raise UserNotFoundError
            if is_admin(admins, user_id):
                await self._take_role(actor, user)
            # Yönetici olmayanda da yapılır. Önceki istek rolü almış, oturumları kapatamamış
            # olabilir.
            try:
                await self._identities.end_sessions(user.subject)
            except IdentityProviderUnavailableError:
                raise AdminChangeFailedError from None

    async def _take_role(self, actor: Actor, user: ListedUser) -> None:
        await self._changes.started(actor, user.user_id, AdminChange.REMOVED)
        try:
            await self._identities.remove_admin_role(user.subject)
        except IdentityProviderUnavailableError:
            # Rol alınmış ama cevabı gelmemiş olabilir.
            still_admin = await self._changes.is_admin_now(user.user_id)
            if still_admin is False:
                return
            outcome = ChangeOutcome.UNKNOWN if still_admin is None else ChangeOutcome.NOT_CHANGED
            raise await self._changes.failed(
                actor, user.user_id, AdminChange.REMOVED, outcome
            ) from None
