"""model'in özetleme ucu (ADR 0020). Gerçek hali adapters/summarizer.py dosyasında."""

import uuid
from collections.abc import Sequence
from typing import Protocol

from chat_service.domain.history import HistoryMessage


class SummaryUnavailableError(Exception):
    """Özet çıkmadı. Sohbet özetsiz sürer, sonraki mesajda yeniden denenir."""


class Summarizer(Protocol):
    async def summarize(self, model_id: uuid.UUID, messages: Sequence[HistoryMessage]) -> str:
        """Bölümün özeti. model_id sohbetin son cevabını yazan modeldir.

        Yönetici özeti kapattıysa da SummaryUnavailableError verir. Her çağrı ücretlidir, tekrar
        denenmez.
        """
        ...
