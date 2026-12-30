"""Kullanım senaryosu: yeni gelen kişi üye olabilir mi?"""

from account_service.domain.signup import OpenTo, SignupNotAllowedError
from account_service.ports.identities import VerifiedEmails
from account_service.ports.rejected_signups import RejectionRecorder
from account_service.ports.signup_settings import SignupRuleReader


class CheckSignup:
    def __init__(
        self, rules: SignupRuleReader, emails: VerifiedEmails, rejected: RejectionRecorder
    ) -> None:
        self._rules = rules
        self._emails = emails
        self._rejected = rejected

    async def __call__(self, subject: str, *, is_admin: bool) -> None:
        """Olamazsa SignupNotAllowedError fırlatır.

        Kural ya da e-posta okunamazsa o hata çağırana çıkar: kişi ne kabul ne reddedilmiş olur.
        """
        # Kuralı yanlış yazan yönetici kendini dışarıda bırakmasın.
        if is_admin:
            return
        rule = await self._rules.read()
        if rule.open_to is OpenTo.EVERYONE:
            return
        # Doğrulanmamış adres sayılmaz, yoksa herkes o alan adından bir adres yazabilirdi.
        email = await self._emails.verified_email(subject)
        if email is None or not rule.allows(email):
            await self._rejected.add(subject)
            raise SignupNotAllowedError
