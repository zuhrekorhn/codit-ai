"""Üyeliğe kabul edilmeyen kişilerin listesi. Gerçek hali adapters/rejected_signups.py'de."""

from datetime import timedelta
from typing import Protocol


class RejectionRecorder(Protocol):
    async def add(self, subject: str) -> None:
        """Reddedildiği anı yazar. Kişi yeniden denerse zaman yenilenir."""
        ...


class RejectedSignups(RejectionRecorder, Protocol):
    async def older_than(self, age: timedelta, limit: int) -> list[str]:
        """Son denemesi bu süreden eski olanlar, en eskisi başta."""
        ...

    async def forget(self, subject: str) -> None: ...
