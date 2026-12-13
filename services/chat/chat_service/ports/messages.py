"""Kayıtlı mesajların okunması. Gerçek hali adapters/messages.py dosyasında."""

import uuid
from typing import Protocol

from chat_service.domain.message import StoredMessage


class MessageReader(Protocol):
    """Başka çalışma alanının ya da silinmiş sohbetin mesajı bulunmamış sayılır."""

    async def get(self, workspace_id: uuid.UUID, message_id: uuid.UUID) -> StoredMessage | None: ...

    async def turns(
        self,
        workspace_id: uuid.UUID,
        conversation_id: uuid.UUID,
        *,
        before_seq: int | None,
        limit: int,
    ) -> list[StoredMessage] | None:
        """En yeni sıradan başlayarak en çok limit sıranın bütün mesajları.

        Sıralar yeniden eskiye, bir sıranın mesajları önce cevaplar sonra soru olarak gelir.
        before_seq verilirse yalnızca ondan önceki sıralar döner. Sohbet yoksa None.
        """
        ...
