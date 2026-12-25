"""Kullanım kayıtlarının saklandığı yer. Gerçek hali adapters/usage_records.py'de (PostgreSQL)."""

from typing import Protocol

from usage_service.domain.usage_record import UsageRecord


class UsageRecords(Protocol):
    """Bütün yazmalar aynı transaction'dadır. Onu bu arayüzü veren taraf açar ve kapatır."""

    async def add(self, record: UsageRecord) -> bool:
        """Ham kaydı ekler. Aynı mesaj daha önce kaydedildiyse dokunmaz ve False döner."""
        ...

    async def add_to_day(self, record: UsageRecord) -> None:
        """Kaydı o günün, çalışma alanının ve modelin özet satırına ekler."""
        ...

    async def add_to_keys(self, record: UsageRecord) -> None:
        """Kaydın tutarını o günün anahtar satırlarına ekler."""
        ...
