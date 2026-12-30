"""Giriş sistemindeki kullanıcı kaydı. Gerçek hali adapters/keycloak.py'de (Keycloak)."""

from collections.abc import Callable
from datetime import timedelta
from typing import Protocol

from account_service.domain.consent import ConsentDocument
from account_service.domain.profile import TokenClaims


class IdentityProviderUnavailableError(Exception):
    """Giriş sistemi şu an işi yapamadı. Sonra yeniden denenir."""


class IdentityProvider(Protocol):
    async def save_claims(self, subject: str, claims: TokenClaims) -> None:
        """Bilgileri kişinin kaydına yazar, sonraki token'ları bunları taşır.

        Yazılamazsa hata fırlatır. Tekrar yazmak zararsızdır.
        """
        ...


class SignupForm(Protocol):
    async def approved_documents(self, subject: str) -> tuple[ConsentDocument, ...]:
        """Kişinin üye olurken işaretlediği metinler, formda gösterilen sürümleriyle."""
        ...


class VerifiedEmails(Protocol):
    async def verified_email(self, subject: str) -> str | None:
        """Kişinin doğruladığı e-posta. Doğrulamadıysa None. Okunamazsa hata fırlatır."""
        ...


class IdentityClosing(Protocol):
    """Kişinin girişini kapatır. Profil açan kod bunu bilmez."""

    async def close(self, subject: str) -> None:
        """Kişi bir daha giriş yapamaz, açık oturumları da sonlanır.

        Kaydı zaten yoksa iş bitmiş sayılır. Tekrar çağırmak zararsızdır. Yapılamazsa
        IdentityProviderUnavailableError fırlatır.
        """
        ...


class IdentityAccess(IdentityClosing, Protocol):
    """Engellenen kişinin kaydı."""

    async def reopen(self, subject: str) -> None:
        """Kapatılan girişi yeniden açar, eski oturumlar geri gelmez. Kuralları close ile aynı."""
        ...


class AdminRoleRemoval(Protocol):
    async def remove_admin_role(self, subject: str) -> None:
        """Kişi yöneticiyse yetkisini alır, değilse bir şey yapmaz. Kuralları close ile aynı."""
        ...


class CredentialReset(Protocol):
    async def reset_credentials(self, subject: str) -> None:
        """Parolayı siler, oturumları kapatır, sonra telefonları siler. Kuralları close ile aynı.

        Yarıda kalırsa hesap korumasız değil, kapalı kalır. Kişi e-postasına gelen bağlantıyla
        yeni parola koyar.
        """
        ...

    async def has_phone(self, subject: str) -> bool:
        """Kişi giriş kodu için telefon tanıtmış mı? Kuralları close ile aynı."""
        ...


class IdentityPromotion(CredentialReset, Protocol):
    """Yönetici yapılan üyenin kaydı."""

    async def give_admin_role(self, subject: str) -> None:
        """Yönetici yetkisi verir. Tekrar çağırmak zararsızdır.

        Verilemezse IdentityProviderUnavailableError fırlatır.
        """
        ...


class IdentityDemotion(AdminRoleRemoval, Protocol):
    """Yetkisi kaldırılan yöneticinin kaydı. Site üyeliği sürer."""

    async def end_sessions(self, subject: str) -> None:
        """Açık oturumları kapatır, kişi yeniden girebilir. Kuralları close ile aynı."""
        ...


class IdentityRemoval(IdentityClosing, AdminRoleRemoval, Protocol):
    """Hesabını silen kişinin kaydı."""

    async def erase(self, subject: str) -> None:
        """Kişinin kaydını kalıcı olarak siler. Kuralları close ile aynıdır."""
        ...


class SignupRemoval(Protocol):
    """Kayıt formunu dolduran ama e-postasını doğrulamayan kişilerin kayıtları."""

    async def unverified_signups(self, older_than: timedelta) -> list[str]:
        """Bu süreden önce açılmış ve hâlâ doğrulanmamış kayıtların kimlikleri.

        Kayıt formundan gelmeyen hesapları, ör. servis hesaplarını ve elle açılan yöneticileri
        döndürmez. Okunamazsa IdentityProviderUnavailableError fırlatır.
        """
        ...

    async def erase_if_unverified(self, subject: str) -> bool:
        """Kayda yeniden bakar, hâlâ doğrulanmamışsa siler. Silmediyse False döner."""
        ...


class RejectedSignupRemoval(Protocol):
    """Kayıt formunu bitiren ama üyeliğe kabul edilmeyen kişilerin kayıtları."""

    async def erase_rejected(self, subject: str, *, is_allowed: Callable[[str], bool]) -> bool:
        """Kişinin e-postası hâlâ kabul edilmiyorsa kaydını siler. Silmediyse False döner.

        Kayıt formundan gelmeyen hesabı silmez. Keycloak cevap vermezse
        IdentityProviderUnavailableError fırlatır.
        """
        ...
