"""Silinmek üzere işaretlenmiş dosyaların satırları (SCHEMA.md, "Dosyanın silinmesi").

İşaretlenen dosyanın anahtarı o anda boşalır, dosya artık açılamaz. Depodaki nesne ve satır sonra
silinir. Gerçek hali adapters/sql_file_deletions.py'de.
"""

import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol


@dataclass(frozen=True)
class MarkedFile:
    id: uuid.UUID
    object_key: str


class FileDeletions(Protocol):
    async def mark_late(self) -> int:
        """Silinen alanlara silmeden sonra gelen dosyaları işaretler, dosyasız bitmiş işlerini
        siler. İşaretlenen dosya sayısını döner."""
        ...

    async def mark_unattached(self, *, older_than: timedelta) -> int:
        """Yüklenmiş ama hiçbir mesaja bağlanmamış eski dosyaları işaretler, sayısını döner."""
        ...

    async def marked_files(self, *, limit: int) -> list[MarkedFile]:
        """Anahtarı silinmiş, nesnesi ve satırı henüz silinmemiş dosyalar."""
        ...

    async def forget(self, file_id: uuid.UUID) -> None:
        """İşaretli dosyanın satırını siler. Nesne önceden silinmiş olmalı.

        Dosyayı üreten iş bitmişse ve başka dosyası kalmadıysa iş de aynı transaction'da silinir.
        Satır yoksa bir şey yapmaz.
        """
        ...
