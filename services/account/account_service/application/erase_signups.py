"""Kullanım senaryosu: e-postası hiç doğrulanmayan üyelik denemelerini siler (#993)."""

import logging

from account_service.domain.deletion import UNVERIFIED_SIGNUP_KEPT_FOR
from account_service.ports.identities import SignupRemoval
from account_service.ports.profiles import ProfileRepository

logger = logging.getLogger(__name__)

# Worker'ın bir turda sildiği en fazla kayıt.
ERASE_BATCH = 100


class EraseUnverifiedSignups:
    """Kayıt yalnızca Keycloak'tadır. Durursa adresin asıl sahibi o adresle üye olamaz.

    Profili olan kimseye dokunmaz: e-postasını sonradan değiştiren, engellenen ya da hesabını
    silen kişinin satırı tbl_users'ta durur. account-worker saatte bir çağırır.
    """

    def __init__(self, profiles: ProfileRepository, signups: SignupRemoval) -> None:
        self._profiles = profiles
        self._signups = signups

    async def __call__(self) -> bool:
        erased = 0
        for subject in await self._signups.unverified_signups(UNVERIFIED_SIGNUP_KEPT_FOR):
            if erased == ERASE_BATCH:
                break
            if await self._profiles.by_subject(subject) is None:
                erased += await self._signups.erase_if_unverified(subject)
        if erased:
            logger.info("account.unverified_signups_erased", extra={"count": erased})
        return True
