"""Kullanım senaryoları: hesabı siler ve kişinin girişini kapatır (DELETE /v1/me)."""

import logging
from datetime import UTC, datetime

from account_service.domain.deletion import (
    DeletedAccount,
    ReauthenticationRequiredError,
    signed_in_recently,
)
from account_service.ports.deletions import AccountDeletions
from account_service.ports.identities import IdentityProviderUnavailableError, IdentityRemoval
from account_service.ports.profiles import ProfileRepository

logger = logging.getLogger(__name__)

# Worker'ın bir turda kapatmayı denediği en fazla hesap.
BATCH_SIZE = 20


class CloseIdentities:
    """Silinen hesapların girişini kapatır. Bekleyenleri account-worker dakikada bir dener."""

    def __init__(self, deletions: AccountDeletions, identities: IdentityRemoval) -> None:
        self._deletions = deletions
        self._identities = identities

    async def __call__(self) -> None:
        for account in await self._deletions.waiting_to_close(BATCH_SIZE):
            await self.close(account)

    async def close(self, account: DeletedAccount) -> None:
        """Giriş sistemi cevap vermezse hesap beklemede kalır, sonraki tur yeniden dener."""
        try:
            await self._identities.close(account.subject)
        except IdentityProviderUnavailableError:
            logger.warning("account.identity_not_closed", extra={"user_id": str(account.user_id)})
            return
        await self._deletions.mark_closed(account.user_id)


class DeleteAccount:
    def __init__(
        self,
        profiles: ProfileRepository,
        deletions: AccountDeletions,
        close_identities: CloseIdentities,
    ) -> None:
        self._profiles = profiles
        self._deletions = deletions
        self._close_identities = close_identities

    async def __call__(self, subject: str, authenticated_at: datetime | None) -> bool:
        """Profil hiç açılmamışsa False döner. Hesap zaten silinmişse bir şey yapmaz."""
        profile = await self._profiles.by_subject(subject)
        if profile is None:
            return False
        if profile.deleted_at is not None:
            return True
        if not signed_in_recently(authenticated_at, datetime.now(UTC)):
            raise ReauthenticationRequiredError
        await self._deletions.delete(profile.user_id)
        # Hesap artık silindi. Giriş şimdi kapatılamazsa worker kapatır, istek yine başarılıdır.
        await self._close_identities.close(DeletedAccount(profile.user_id, subject))
        return True
