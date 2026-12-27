"""Şikâyetlerin saklanması. Gerçek hali adapters/message_reports.py dosyasında."""

import uuid
from typing import Protocol

from chat_service.domain.report import Report


class MessageReports(Protocol):
    async def add(self, message_id: uuid.UUID, report: Report) -> None:
        """Şikâyeti yazar. Bu cevap daha önce şikâyet edildiyse ilk kayıt kalır.

        Mesajın kimin olduğuna bakmaz, onu çağıran denetler.
        """
        ...
