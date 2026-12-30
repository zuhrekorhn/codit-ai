"""Kullanım senaryosu: telefonunu kaybeden yöneticinin telefonu sıfırlanır (ADR 0012)."""

import uuid

from account_service.application.admin_changes import AdminChanges, is_admin
from account_service.domain.admin_change import (
    AdminChange,
    ChangeOutcome,
    NotAnAdminError,
    SelfResetError,
)
from account_service.domain.block import Actor
from account_service.domain.listed_user import UserNotFoundError
from account_service.ports.identities import CredentialReset, IdentityProviderUnavailableError
from account_service.ports.user_list import UserList


class ResetAdminPhone:
    def __init__(self, users: UserList, identities: CredentialReset, changes: AdminChanges) -> None:
        self._users = users
        self._identities = identities
        self._changes = changes

    async def __call__(self, actor: Actor, user_id: uuid.UUID) -> None:
        if user_id == actor.user_id:
            raise SelfResetError
        async with self._changes.begin(actor) as admins:
            user = await self._users.by_id(user_id)
            if user is None:
                raise UserNotFoundError
            if not is_admin(admins, user_id):
                raise NotAnAdminError
            await self._changes.started(actor, user_id, AdminChange.PHONE_RESET)
            try:
                await self._identities.reset_credentials(user.subject)
            except IdentityProviderUnavailableError:
                outcome = await self._outcome(user.subject)
                raise await self._changes.failed(
                    actor, user_id, AdminChange.PHONE_RESET, outcome
                ) from None

    async def _outcome(self, subject: str) -> ChangeOutcome:
        """Telefon en son silinir. Duruyorsa iş bitmemiştir, yoksa kesin bir şey söylenemez."""
        try:
            has_phone = await self._identities.has_phone(subject)
        except IdentityProviderUnavailableError:
            return ChangeOutcome.UNKNOWN
        return ChangeOutcome.NOT_CHANGED if has_phone else ChangeOutcome.UNKNOWN
