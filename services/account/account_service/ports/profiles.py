"""Profillerin saklandığı yer. Gerçek hali adapters/profiles.py'de (PostgreSQL)."""

from typing import Protocol

from account_service.domain.profile import NewProfile, Profile, UserRegistered


class ProfileRepository(Protocol):
    async def by_subject(self, subject: str) -> Profile | None:
        """Keycloak kimliğine (sub) göre profili bulur, silinmiş hesabı da döner."""
        ...

    async def add(self, profile: NewProfile, event: UserRegistered) -> bool:
        """Profili, alanı, üyeliği ve olayı birlikte kaydeder: ya hepsi ya hiçbiri.

        Aynı kişinin profili bu arada açılmışsa hiçbir şey yazmaz ve False döner.
        """
        ...
