"""Panelden indirilen kullanıcı raporunun kaydı. Gerçek hali adapters/report_downloads.py'de."""

from datetime import date
from typing import Protocol

from account_service.domain.block import Actor


class ReportDownloads(Protocol):
    async def record(self, actor: Actor, first: date, last: date) -> None:
        """Dosya verilmeden önce çağrılır. Yazılamazsa hata verir ve dosya verilmez (ADR 0008)."""
        ...
