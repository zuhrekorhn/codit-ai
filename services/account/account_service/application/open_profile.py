"""Kullanım senaryosu: girişte profili bulur, yoksa açar (POST /v1/me)."""

from dataclasses import dataclass

from account_service.domain.profile import (
    AccountDeletedError,
    AssignedIds,
    Profile,
    UserRegistered,
    new_profile,
)
from account_service.ports.identities import IdentityProvider
from account_service.ports.profiles import ProfileRepository


@dataclass(frozen=True)
class OpenedProfile:
    profile: Profile
    created: bool


class OpenProfile:
    def __init__(self, profiles: ProfileRepository, identities: IdentityProvider) -> None:
        self._profiles = profiles
        self._identities = identities

    async def __call__(
        self, subject: str, name: str | None, token_ids: AssignedIds | None = None
    ) -> OpenedProfile:
        """token_ids: kişinin token'ında şu an yazan kimlikler, ilk girişte yoktur."""
        created = False
        profile = await self._profiles.by_subject(subject)
        if profile is None:
            draft = new_profile(subject, name)
            event = UserRegistered(draft.user_id, draft.workspace.workspace_id)
            # False dönerse aynı anda gelen başka bir istek profili bizden önce açmıştır.
            created = await self._profiles.add(draft, event)
            profile = await self._profiles.by_subject(subject)
        if profile is None:
            raise RuntimeError("profile is missing right after it was added")
        if profile.deleted_at is not None:
            raise AccountDeletedError
        # Profil kaydedildikten sonra yazılır. Yazılamazsa hata çağırana çıkar, profil açık
        # kalır ve sonraki girişte yeniden denenir.
        if token_ids != profile.ids:
            await self._identities.save_ids(subject, profile.ids)
        return OpenedProfile(profile, created)
