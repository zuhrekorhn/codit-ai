"""Yönetici işlemlerinin ortak kuralları: sıra, yetki ve işlem geçmişi (ADR 0008, ADR 0012)."""

import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from account_service.application.current_admins import CurrentAdmins
from account_service.domain.admin_change import (
    AdminChange,
    AdminChangeFailedError,
    AdminChangeInProgressError,
    ChangeOutcome,
)
from account_service.domain.block import Actor, ActorNotAdminError
from account_service.domain.current_admin import CurrentAdmin
from account_service.ports.admin_audit import AdminAudit
from account_service.ports.admin_lock import AdminLock

logger = logging.getLogger(__name__)


class AdminChanges:
    def __init__(
        self, current_admins: CurrentAdmins, admin_lock: AdminLock, audit: AdminAudit
    ) -> None:
        self._current_admins = current_admins
        self._admin_lock = admin_lock
        self._audit = audit

    @asynccontextmanager
    async def begin(self, actor: Actor) -> AsyncIterator[tuple[CurrentAdmin, ...]]:
        """Bloğun içinde başka yönetici işlemi yürümez. Şu anki yöneticileri verir."""
        async with self._admin_lock.try_hold() as is_held:
            if not is_held:
                raise AdminChangeInProgressError
            admins = await self._current_admins()
            if admins is None:
                raise AdminChangeFailedError
            # Kilit altında bakılır. İki yönetici birbirini kaldırırsa ikincisi artık yönetici
            # değildir.
            if not any(admin.user_id == actor.user_id and admin.can_sign_in for admin in admins):
                raise ActorNotAdminError
            yield admins

    async def started(self, actor: Actor, user_id: uuid.UUID, change: AdminChange) -> None:
        """Giriş sistemine yazmadan önce çağrılır."""
        await self._audit.started(actor, user_id, change)

    async def failed(
        self, actor: Actor, user_id: uuid.UUID, change: AdminChange, outcome: ChangeOutcome
    ) -> AdminChangeFailedError:
        """Yarıda kaldığını kaydeder. Döndürdüğü hatayı çağıran fırlatır."""
        logger.warning("account.admin_change_failed", extra={"outcome": outcome.value})
        await self._audit.failed(actor, user_id, change, outcome)
        return AdminChangeFailedError()

    async def is_admin_now(self, user_id: uuid.UUID) -> bool | None:
        """Yarıda kalan işlemden sonra sonuca yeniden bakar. Okunamazsa None döner."""
        admins = await self._current_admins()
        return None if admins is None else is_admin(admins, user_id)


def is_admin(admins: tuple[CurrentAdmin, ...], user_id: uuid.UUID) -> bool:
    return any(admin.user_id == user_id for admin in admins)
