"""Giriş sistemindeki kullanıcı kaydı. Gerçek hali adapters/keycloak.py'de (Keycloak)."""

from typing import Protocol

from account_service.domain.profile import TokenClaims


class IdentityProvider(Protocol):
    async def save_claims(self, subject: str, claims: TokenClaims) -> None:
        """Bilgileri kişinin kaydına yazar, sonraki token'ları bunları taşır.

        Yazılamazsa hata fırlatır. Tekrar yazmak zararsızdır.
        """
        ...
