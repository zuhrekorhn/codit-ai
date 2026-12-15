"""Giriş sistemindeki kullanıcı kaydı. Gerçek hali adapters/keycloak.py'de (Keycloak)."""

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


class IdentityRemoval(Protocol):
    """Hesabını silen kişinin kaydı. Profil açan kod bunu bilmez."""

    async def close(self, subject: str) -> None:
        """Kişi bir daha giriş yapamaz, açık oturumları da sonlanır.

        Kaydı zaten yoksa iş bitmiş sayılır. Tekrar çağırmak zararsızdır. Yapılamazsa
        IdentityProviderUnavailableError fırlatır.
        """
        ...

    async def erase(self, subject: str) -> None:
        """Kişinin kaydını kalıcı olarak siler. Kuralları close ile aynıdır."""
        ...
