"""Kullanım senaryosu: girişte profili bulur, yoksa açar (POST /v1/me)."""

import uuid
from dataclasses import dataclass

from account_service.application.check_signup import CheckSignup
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
from account_service.ports.trials import TrialClaims, TrialTokenReader


@dataclass(frozen=True)
class OpenedProfile:
    profile: Profile
    consents: tuple[ConsentState, ...]
    created: bool
    # Ziyaretçiyken yazdığı deneme oturumu. chat sohbeti bununla hesaba geçirir.
    trial_session_id: uuid.UUID | None = None


class OpenProfile:
    def __init__(
        self,
        profiles: ProfileRepository,
        identities: IdentityProvider,
        import_consents: ImportSignupConsents,
        trials: TrialClaims,
        trial_tokens: TrialTokenReader,
        check_signup: CheckSignup,
    ) -> None:
        self._profiles = profiles
        self._identities = identities
        self._import_consents = import_consents
        self._trials = trials
        self._trial_tokens = trial_tokens
        self._check_signup = check_signup

    async def __call__(
        self,
        subject: str,
        name: str | None,
        token: TokenClaims | None = None,
        *,
        trial_token: str | None = None,
        is_admin: bool = False,
    ) -> OpenedProfile:
        """token: kişinin token'ında şu an yazanlar, ilk girişte yoktur.

        trial_token: ziyaretçiyken aldığı misafir token'ı. Geçersizse giriş yine başarılıdır.
        Üyelik bu kişiye kapalıysa SignupNotAllowedError fırlatır.
        """
        trial = None if trial_token is None else self._trial_tokens.read(trial_token)
        created = False
        profile = await self._profiles.by_subject(subject)
        if profile is None:
            # Yalnızca yeni kişiye bakılır, bugünkü üyeler kural değişince de girebilir.
            await self._check_signup(subject, is_admin=is_admin)
            draft = new_profile(subject, name)
            event = UserRegistered(draft.user_id, draft.workspace.workspace_id, trial)
            # False dönerse aynı anda gelen başka bir istek profili bizden önce açmıştır.
            created = await self._profiles.add(draft, event)
            profile = await self._profiles.by_subject(subject)
        if profile is None:
            raise RuntimeError("profile is missing right after it was added")
        if profile.deleted_at is not None:
            raise AccountDeletedError
        # Yeni açılan profil oturumu zaten bağladı. Önceden üye olan kişininki burada bağlanır.
        if trial is not None and not await self._trials.claim(trial, profile.user_id):
            trial = None
        # Profil kaydedildikten sonra yazılır. Yazılamazsa hata çağırana çıkar, profil açık
        # kalır ve sonraki girişte yeniden denenir.
        consents = await self._import_consents(subject, profile.user_id)
        claims = TokenClaims(profile.ids, granted_required(consents))
        if token != claims:
            await self._identities.save_claims(subject, claims)
        return OpenedProfile(profile, consents, created, trial)
