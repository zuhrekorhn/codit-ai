"""Kullanım senaryosu: tamamlanmayan ve kabul edilmeyen üyelik denemelerini siler."""

import logging

from account_service.domain.deletion import REJECTED_SIGNUP_KEPT_FOR, UNVERIFIED_SIGNUP_KEPT_FOR
from account_service.ports.identities import RejectedSignupRemoval, SignupRemoval
from account_service.ports.profiles import ProfileRepository
from account_service.ports.rejected_signups import RejectedSignups
from account_service.ports.signup_settings import SignupRuleReader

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


class EraseRejectedSignups:
    """Üyeliğe kabul edilmeyen kişinin adı ve e-postası Keycloak'ta kalmasın.

    Arada kural değişmiş ya da kişi üye olmuş olabilir, bu yüzden ikisine de yeniden bakılır.
    account-worker saatte bir çağırır.
    """

    def __init__(
        self,
        rejected: RejectedSignups,
        rules: SignupRuleReader,
        profiles: ProfileRepository,
        signups: RejectedSignupRemoval,
    ) -> None:
        self._rejected = rejected
        self._rules = rules
        self._profiles = profiles
        self._signups = signups

    async def __call__(self) -> bool:
        erased = 0
        for subject in await self._rejected.older_than(REJECTED_SIGNUP_KEPT_FOR, ERASE_BATCH):
            rule = await self._rules.read()
            if await self._profiles.by_subject(subject) is None:
                erased += await self._signups.erase_rejected(subject, is_allowed=rule.allows)
            # Keycloak'taki kayıt silinmeden bu satır silinseydi kişi bir daha bulunamazdı.
            await self._rejected.forget(subject)
        if erased:
            logger.info("account.rejected_signups_erased", extra={"count": erased})
        return True
