"""Misafirin sohbetinin hesaba bağlanması. Gerçek halleri adapters/conversation_claims.py'de
(PostgreSQL) ve adapters/account_trials.py'de (account)."""

import uuid
from typing import Protocol

from chat_service.domain.owner import Guest, Member


class ConversationClaims(Protocol):
    async def claim(self, guest: Guest, member: Member) -> list[uuid.UUID]:
        """Misafirin sahipsiz sohbetlerini üyeye verir.

        Bu oturumdan gelip artık üyenin alanında olan bütün sohbetlerin kimliklerini döner.
        Tekrar çağrılınca aynı listeyi verir.
        """
        ...


class TrialOwners(Protocol):
    async def owner_of(self, guest: Guest) -> uuid.UUID | None:
        """Deneme oturumunun bağlandığı kullanıcı. Bağlanmamışsa ya da oturum yoksa None."""
        ...
