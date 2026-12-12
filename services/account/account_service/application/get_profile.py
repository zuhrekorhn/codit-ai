"""Kullanım senaryosu: giriş yapan kişinin profilini okur (GET /v1/me)."""

from account_service.domain.profile import AccountDeletedError, Profile
from account_service.ports.profiles import ProfileRepository


class GetProfile:
    def __init__(self, profiles: ProfileRepository) -> None:
        self._profiles = profiles

    async def __call__(self, subject: str) -> Profile | None:
        """Profil henüz açılmamışsa None döner, hesap silinmişse hata fırlatır."""
        profile = await self._profiles.by_subject(subject)
        if profile is not None and profile.deleted_at is not None:
            raise AccountDeletedError
        return profile
