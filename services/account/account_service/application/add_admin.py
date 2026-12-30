"""Kullanım senaryosu: yönetici bir üyeyi e-postasıyla yönetici yapar (ADR 0012)."""

from account_service.application.admin_changes import AdminChanges, is_admin
from account_service.domain.admin import Admin
from account_service.domain.admin_change import (
    AdminChange,
    AdminChangeFailedError,
    ChangeOutcome,
    EmailNotVerifiedError,
    UserBlockedError,
)
from account_service.domain.block import AccountDeletedError, Actor
from account_service.domain.listed_user import ListedUser, UserNotFoundError
from account_service.ports.admin_directory import DirectoryMember, MemberLookup
from account_service.ports.identities import IdentityPromotion, IdentityProviderUnavailableError
from account_service.ports.user_directory import DirectoryUnavailableError
from account_service.ports.user_list import UserList


class AddAdmin:
    def __init__(
        self,
        directory: MemberLookup,
        users: UserList,
        identities: IdentityPromotion,
        changes: AdminChanges,
    ) -> None:
        self._directory = directory
        self._users = users
        self._identities = identities
        self._changes = changes

    async def __call__(self, actor: Actor, email: str) -> tuple[Admin, bool]:
        """Yöneticiyi ve şimdi mi yönetici olduğunu döner. Zaten yöneticiyse bir şey silmez."""
        async with self._changes.begin(actor) as admins:
            member, user = await self._find(email)
            if user.deleted_at is not None:
                raise AccountDeletedError
            is_blocked = user.blocked_at is not None or not member.is_enabled
            if is_admin(admins, user.user_id):
                admin = _admin(member, user, has_phone=member.has_phone, is_blocked=is_blocked)
                return admin, False
            if is_blocked:
                raise UserBlockedError
            if not member.is_email_verified:
                raise EmailNotVerifiedError
            await self._promote(actor, user)
            return _admin(member, user, has_phone=False, is_blocked=False), True

    async def _find(self, email: str) -> tuple[DirectoryMember, ListedUser]:
        try:
            member = await self._directory.member(email)
        except DirectoryUnavailableError:
            raise AdminChangeFailedError from None
        if member is None:
            raise UserNotFoundError
        user = (await self._users.by_subjects([member.subject])).get(member.subject)
        if user is None:
            # Üye olmuş ama siteye hiç girmemiş.
            raise UserNotFoundError
        return member, user

    async def _promote(self, actor: Actor, user: ListedUser) -> None:
        await self._changes.started(actor, user.user_id, AdminChange.ADDED)
        try:
            # Eski parolasını bilen biri panele ondan önce girip kendi telefonunu tanıtabilirdi.
            # Rol en son verilir, yarıda kalırsa kişi yönetici olmaz.
            await self._identities.reset_credentials(user.subject)
            await self._identities.give_admin_role(user.subject)
        except IdentityProviderUnavailableError:
            # Rol verilmiş ama cevabı gelmemiş olabilir.
            became_admin = await self._changes.is_admin_now(user.user_id)
            if became_admin:
                return
            outcome = ChangeOutcome.UNKNOWN if became_admin is None else ChangeOutcome.NOT_CHANGED
            raise await self._changes.failed(
                actor, user.user_id, AdminChange.ADDED, outcome
            ) from None


def _admin(
    member: DirectoryMember, user: ListedUser, *, has_phone: bool, is_blocked: bool
) -> Admin:
    return Admin(user.user_id, user.display_name, member.email, has_phone, is_blocked)
