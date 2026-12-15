"""Kullanım senaryosu: girişte profili bulur, yoksa açar (POST /v1/me)."""

from dataclasses import dataclass

from account_service.application.consents import ImportSignupConsents
from account_service.domain.consent import ConsentState, granted_required
from account_service.domain.profile import (
    AccountDeletedError,
    Profile,
    TokenClaims,
    UserRegistered,
    new_profile,
)
from account_service.ports.identities import IdentityProvider
from account_service.ports.profiles import ProfileRepository


@dataclass(frozen=True)
class OpenedProfile:
    profile: Profile
    consents: tuple[ConsentState, ...]
    created: bool


class OpenProfile:
    def __init__(
        self,
        profiles: ProfileRepository,
        identities: IdentityProvider,
        import_consents: ImportSignupConsents,
    ) -> None:
        self._profiles = profiles
        self._identities = identities
        self._import_consents = import_consents

    async def __call__(
        self, subject: str, name: str | None, token: TokenClaims | None = None
    ) -> OpenedProfile:
        """token: kişinin token'ında şu an yazanlar, ilk girişte yoktur."""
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
        consents = await self._import_consents(subject, profile.user_id)
        claims = TokenClaims(profile.ids, granted_required(consents))
        if token != claims:
            await self._identities.save_claims(subject, claims)
        return OpenedProfile(profile, consents, created)
