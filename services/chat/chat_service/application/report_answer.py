"""Cevabı şikâyet etme."""

import uuid
from dataclasses import replace

from chat_service.application.read_messages import ReadMessages
from chat_service.domain.message import StoredMessage
from chat_service.domain.owner import Owner
from chat_service.domain.report import CannotReportError, Report
from chat_service.ports.message_reports import MessageReports


class ReportAnswer:
    def __init__(self, read: ReadMessages, reports: MessageReports) -> None:
        self._read = read
        self._reports = reports

    async def __call__(self, owner: Owner, message_id: uuid.UUID, report: Report) -> StoredMessage:
        """Şikâyeti kaydeder ve mesajın yeni halini döner.

        Mesaj yoksa ya da başka bir alanınsa MessageNotFoundError, şikâyet edilemiyorsa
        CannotReportError verir.
        """
        message = await self._read.one(owner, message_id)
        # Biten cevap bir daha değişmez, bu yüzden denetimle yazma ayrı adımlar olabilir.
        if not message.can_be_rated:
            raise CannotReportError
        await self._reports.add(message_id, report)
        return replace(message, is_reported=True)
