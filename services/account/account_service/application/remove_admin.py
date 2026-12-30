"""Kullanım senaryosu: yönetici başka bir yöneticinin yetkisini kaldırır (ADR 0012)."""

import logging
import uuid

from account_service.application.current_admins import CurrentAdmins
from account_service.domain.admin_change import (
    AdminChange,
    AdminChangeFailedError,
    AdminChangeInProgressError,
    ChangeOutcome,
    SelfRemovalError,
)
from account_service.domain.block import Actor, ActorNotAdminError
from account_service.domain.current_admin import CurrentAdmin
from account_service.domain.listed_user import ListedUser, UserNotFoundError
from account_service.ports.admin_audit import AdminAudit
from account_service.ports.admin_lock import AdminLock
from account_service.ports.identities import IdentityDemotion, IdentityProviderUnavailableError
from account_service.ports.user_list import UserList

logger = logging.getLogger(__name__)


class RemoveAdmin:
    def __init__(
        self,
        users: UserList,
        identities: IdentityDemotion,
        current_admins: CurrentAdmins,
        admin_lock: AdminLock,
        audit: AdminAudit,
    ) -> None:
        self._users = users
        self._identities = identities
        self._current_admins = current_admins
        self._admin_lock = admin_lock
        self._audit = audit

    async def __call__(self, actor: Actor, user_id: uuid.UUID) -> None:
        if user_id == actor.user_id:
            raise SelfRemovalError
        async with self._admin_lock.try_hold() as is_held:
            if not is_held:
                raise AdminChangeInProgressError
            await self._remove(actor, user_id)

    async def _remove(self, actor: Actor, user_id: uuid.UUID) -> None:
        admins = await self._current_admins()
        if admins is None:
            raise AdminChangeFailedError
        # Kilit altında bakılır. İki yönetici birbirini kaldırırsa ikincisi artık yönetici değildir.
        if not any(admin.user_id == actor.user_id and admin.can_sign_in for admin in admins):
            raise ActorNotAdminError
        user = await self._users.by_id(user_id)
        if user is None:
            raise UserNotFoundError
        if _is_admin(admins, user_id):
            await self._take_role(actor, user)
        # Yönetici olmayanda da yapılır. Önceki istek rolü almış, oturumları kapatamamış olabilir.
        try:
            await self._identities.end_sessions(user.subject)
        except IdentityProviderUnavailableError:
            raise AdminChangeFailedError from None

    async def _take_role(self, actor: Actor, user: ListedUser) -> None:
        await self._audit.started(actor, user.user_id, AdminChange.REMOVED)
        try:
            await self._identities.remove_admin_role(user.subject)
        except IdentityProviderUnavailableError:
            # Rol alınmış ama cevabı gelmemiş olabilir.
            admins = await self._current_admins()
            if admins is not None and not _is_admin(admins, user.user_id):
                return
            outcome = ChangeOutcome.UNKNOWN if admins is None else ChangeOutcome.NOT_CHANGED
            logger.warning("account.admin_not_removed", extra={"outcome": outcome.value})
            await self._audit.failed(actor, user.user_id, AdminChange.REMOVED, outcome)
            raise AdminChangeFailedError from None


def _is_admin(admins: tuple[CurrentAdmin, ...], user_id: uuid.UUID) -> bool:
    return any(admin.user_id == user_id for admin in admins)
