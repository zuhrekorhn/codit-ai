"""Kullanım senaryosu: üye olan ya da giriş yapan misafirin sohbetini hesabına geçirir.

Sırası services/chat/SCHEMA.md'de, "Anonim sohbetin hesaba bağlanması" başlığında.
"""

import uuid

from chat_service.domain.owner import Guest, Member
from chat_service.ports.conversation_claims import ConversationClaims, TrialOwners


class NotYourTrialError(Exception):
    """Deneme oturumu bu kullanıcıya bağlı değil."""


class ClaimConversations:
    def __init__(self, owners: TrialOwners, claims: ConversationClaims) -> None:
        self._owners = owners
        self._claims = claims

    async def __call__(self, guest: Guest, member: Member) -> list[uuid.UUID]:
        # Misafir token'ını ele geçiren biri sohbeti kendi hesabına alamasın. Oturumun kime ait
        # olduğunu yalnızca account bilir.
        if await self._owners.owner_of(guest) != member.user_id:
            raise NotYourTrialError
        return await self._claims.claim(guest, member)
