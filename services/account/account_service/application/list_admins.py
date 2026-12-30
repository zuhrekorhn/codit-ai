"""Yönetici panele kimlerin girebildiğine bakar. Rol Keycloak'ta, profil veritabanında durur."""

from account_service.domain.admin import Admin
from account_service.domain.listed_user import ListedUser
from account_service.ports.admin_directory import AdminDirectory, DirectoryAdmin
from account_service.ports.user_list import UserList

NO_NAME = "Adı yok"


class ListAdmins:
    def __init__(self, directory: AdminDirectory, users: UserList) -> None:
        self._directory = directory
        self._users = users

    async def __call__(self) -> tuple[Admin, ...]:
        found = await self._directory.admins()
        profiles = await self._users.by_subjects([admin.subject for admin in found])
        admins = [
            _admin(admin, profile)
            for admin in found
            # Hesabını silen kişi giriş yapamaz, kaydı Keycloak'ta bir süre daha durur.
            if (profile := profiles.get(admin.subject)) is None or profile.deleted_at is None
        ]
        return tuple(sorted(admins, key=lambda admin: admin.sort_key))


def _admin(found: DirectoryAdmin, profile: ListedUser | None) -> Admin:
    return Admin(
        user_id=None if profile is None else profile.user_id,
        display_name=(found.name or NO_NAME) if profile is None else profile.display_name,
        email=found.email,
        has_phone=found.has_phone,
        # Engel Keycloak'a biraz geç işlenebilir.
        is_blocked=not found.is_enabled or (profile is not None and profile.blocked_at is not None),
    )
