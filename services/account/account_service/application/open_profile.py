"""Kullanım senaryosu: girişte profili bulur, yoksa açar (POST /v1/me)."""

from dataclasses import dataclass

from account_service.domain.profile import (
    AccountDeletedError,
    Profile,
    UserRegistered,
    new_profile,
)
from account_service.ports.profiles import ProfileRepository


@dataclass(frozen=True)
class OpenedProfile:
    profile: Profile
    created: bool


class OpenProfile:
    def __init__(self, profiles: ProfileRepository) -> None:
        self._profiles = profiles

    async def __call__(self, subject: str, name: str | None) -> OpenedProfile:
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
        return OpenedProfile(profile, created)
