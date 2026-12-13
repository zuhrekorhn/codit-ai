"""Mesajları okuma: tek mesaj, sohbetin sayfaları ve bir sıranın bütün sürümleri."""

import uuid
from dataclasses import dataclass
from itertools import groupby

from chat_service.domain.conversation import ConversationNotFoundError
from chat_service.domain.message import StoredMessage, shown_answer
from chat_service.ports.messages import MessageReader


class MessageNotFoundError(Exception):
    """Mesaj yok, silinmiş ya da başka bir çalışma alanının."""


@dataclass(frozen=True)
class MessagePage:
    items: list[StoredMessage]
    # Sonraki sayfa bu sıradan öncekilerle başlar. None: liste bitti.
    next_before_seq: int | None


class ReadMessages:
    def __init__(self, messages: MessageReader) -> None:
        self._messages = messages

    async def one(self, workspace_id: uuid.UUID, message_id: uuid.UUID) -> StoredMessage:
        message = await self._messages.get(workspace_id, message_id)
        if message is None:
            raise MessageNotFoundError
        return message

    async def page(
        self,
        workspace_id: uuid.UUID,
        conversation_id: uuid.UUID,
        *,
        before_seq: int | None,
        limit: int,
    ) -> MessagePage:
        """Her sıranın gösterilen cevabı ve sorusu, yeniden eskiye."""
        # Bir sıra fazla istenir, böylece başka sayfa olup olmadığı anlaşılır.
        messages = await self._turns(workspace_id, conversation_id, before_seq, limit + 1)
        turns = [list(group) for _, group in groupby(messages, key=lambda item: item.seq)]
        shown = turns[:limit]
        return MessagePage(
            items=[message for turn in shown for message in _shown(turn)],
            next_before_seq=shown[-1][0].seq if len(turns) > limit else None,
        )

    async def versions(
        self, workspace_id: uuid.UUID, conversation_id: uuid.UUID, seq: int
    ) -> MessagePage:
        """Tek bir sıranın bütün cevap sürümleri ve sorusu. Böyle bir sıra yoksa liste boştur."""
        messages = await self._turns(workspace_id, conversation_id, seq + 1, 1)
        return MessagePage([item for item in messages if item.seq == seq], None)

    async def _turns(
        self,
        workspace_id: uuid.UUID,
        conversation_id: uuid.UUID,
        before_seq: int | None,
        limit: int,
    ) -> list[StoredMessage]:
        messages = await self._messages.turns(
            workspace_id, conversation_id, before_seq=before_seq, limit=limit
        )
        if messages is None:
            raise ConversationNotFoundError
        return messages


def _shown(turn: list[StoredMessage]) -> list[StoredMessage]:
    answer = shown_answer([message for message in turn if message.role == "assistant"])
    return [message for message in turn if message.role == "user" or message is answer]
