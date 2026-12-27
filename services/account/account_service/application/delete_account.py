"""Kullanım senaryoları: hesabı siler (DELETE /v1/me), kişinin girişini kapatır ve süresi
dolunca kimliğini siler."""

import logging
from datetime import UTC, datetime

from account_service.domain.deletion import (
    IDENTITY_KEPT_FOR,
    DeletedAccount,
    ReauthenticationRequiredError,
    signed_in_recently,
)
from account_service.ports.deletions import AccountDeletions
from account_service.ports.identities import IdentityProviderUnavailableError, IdentityRemoval
from account_service.ports.profiles import ProfileRepository

logger = logging.getLogger(__name__)

# Worker'ın bir turda denediği en fazla hesap.
CLOSE_BATCH = 20
ERASE_BATCH = 100


class CloseIdentities:
    """Silinen hesapların girişini kapatır. Bekleyenleri account-worker dakikada bir dener."""

    def __init__(self, deletions: AccountDeletions, identities: IdentityRemoval) -> None:
        self._deletions = deletions
        self._identities = identities

    async def __call__(self) -> bool:
        """Biri bile kapatılamazsa False döner, worker turu başarılı saymaz."""
        waiting = await self._deletions.waiting_to_close(CLOSE_BATCH)
        return all([await self.close(account) for account in waiting])

    async def close(self, account: DeletedAccount) -> bool:
        """Giriş sistemi cevap vermezse hesap beklemede kalır, sonraki tur yeniden dener."""
        try:
            await self._identities.close(account.subject)
        except IdentityProviderUnavailableError:
            logger.warning("account.identity_not_closed", extra={"user_id": str(account.user_id)})
            return False
        await self._deletions.mark_closed(account.user_id)
        return True


class EraseIdentities:
    """Silineli 25 gün olan hesapların kimliğini siler. account-worker saatte bir çağırır."""

    def __init__(self, deletions: AccountDeletions, identities: IdentityRemoval) -> None:
        self._deletions = deletions
        self._identities = identities

    async def __call__(self) -> bool:
        """Biri bile silinemezse False döner, worker turu başarılı saymaz."""
        all_erased = True
        for account in await self._deletions.waiting_to_erase(IDENTITY_KEPT_FOR, ERASE_BATCH):
            try:
                await self._identities.erase(account.subject)
            except IdentityProviderUnavailableError:
                # Buradaki kimlik değişmez, yoksa Keycloak'taki kayıt bir daha bulunamazdı.
                logger.error("account.identity_not_erased", extra={"user_id": str(account.user_id)})
                all_erased = False
                continue
            await self._deletions.mark_erased(account.user_id)
        return all_erased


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
