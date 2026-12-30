"""Şu an kim yönetici? Token'daki rol birkaç dakika eski olabilir, bu yüzden Keycloak'a bakılır."""

from account_service.domain.current_admin import CurrentAdmin
from account_service.ports.admin_directory import AdminRoles
from account_service.ports.user_directory import DirectoryUnavailableError
from account_service.ports.user_list import UserList


class CurrentAdmins:
    def __init__(self, roles: AdminRoles, users: UserList) -> None:
        self._roles = roles
        self._users = users

    async def __call__(self) -> tuple[CurrentAdmin, ...] | None:
        """Hesabını silenler dışındaki yöneticiler. Keycloak cevap vermezse None döner."""
        try:
            holders = await self._roles.admin_subjects()
        except DirectoryUnavailableError:
            return None
        profiles = await self._users.by_subjects(list(holders))
        admins = []
        for subject, is_enabled in holders.items():
            profile = profiles.get(subject)
            if profile is None:
                admins.append(CurrentAdmin(subject, None, is_enabled))
            elif profile.deleted_at is None:
                # Engel Keycloak'a biraz geç işlenebilir.
                can_sign_in = is_enabled and profile.blocked_at is None
                admins.append(CurrentAdmin(subject, profile.user_id, can_sign_in))
        return tuple(admins)
