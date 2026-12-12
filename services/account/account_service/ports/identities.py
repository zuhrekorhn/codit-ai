"""Giriş sistemindeki kullanıcı kaydı. Gerçek hali adapters/keycloak.py'de (Keycloak)."""

from typing import Protocol

from account_service.domain.profile import AssignedIds


class IdentityProvider(Protocol):
    async def save_ids(self, subject: str, ids: AssignedIds) -> None:
        """Kimlikleri kişinin kaydına yazar, sonraki token'ları bunları taşır.

        Yazılamazsa hata fırlatır. Tekrar yazmak zararsızdır.
        """
        ...
