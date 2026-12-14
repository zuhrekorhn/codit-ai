"""İsteği yapan kişinin profilini bulan ortak bağımlılık."""

from collections.abc import Awaitable, Callable
from typing import Annotated

from codit_platform.auth import Identity, current_identity, current_user
from codit_platform.problems import ProblemError
from fastapi import Depends

from account_service.application.get_profile import GetProfile
from account_service.domain.profile import AccountDeletedError, AssignedIds, Profile, TokenClaims


def token_claims(person: Identity) -> TokenClaims | None:
    """Token'da şu an yazan bilgiler. İlk girişte kimlik olmadığı için None döner."""
    if person.user_id is None:
        return None
    return TokenClaims(AssignedIds(person.user_id, person.workspace_ids), person.consents)


def profile_of_caller(get_profile: GetProfile) -> Callable[..., Awaitable[Profile]]:
    """Profili olmayan 401 profile_required, silinmiş hesap 409 account_deleted alır."""

    # current_user: uid'si olmayan token'ı 401 profile_required ile geri çevirir. Profil yine de
    # Keycloak kimliğiyle aranır, çünkü account'ta kişinin asıl anahtarı odur (SCHEMA.md).
    async def find(
        person: Annotated[Identity, Depends(current_identity)],
        _: Annotated[object, Depends(current_user)],
    ) -> Profile:
        try:
            profile = await get_profile(person.subject)
        except AccountDeletedError:
            raise ProblemError(409, "account_deleted") from None
        if profile is None:
            raise ProblemError(401, "profile_required")
        return profile

    return find
