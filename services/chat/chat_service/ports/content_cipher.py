"""Mesaj içeriğini, sohbet başlığını ve isteğin hash'ini şifreler (ADR 0009).

Gerçek hali adapters/data_keys.py'de.
"""

import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol


class DecryptionError(Exception):
    """Şifreli değer açılamadı: değiştirilmiş, başka bir satıra ait ya da anahtarı yok."""


class Purpose(StrEnum):
    """Değerin ne olduğu. Başlık, mesaj içeriği olarak açılamaz."""

    TITLE = "title"
    BODY = "body"
    REQUEST_HASH = "request_hash"
    SUMMARY = "summary"
    REPORT_NOTE = "report_note"


@dataclass(frozen=True)
class EncryptedValue:
    """Veritabanına yazılan şifreli değer ve onu şifreleyen veri anahtarının kimliği."""

    key_id: str
    # Şifreli değer de log'a yazılmaz (ADR 0009), bu yüzden repr'de görünmez.
    ciphertext: bytes = field(repr=False)


class ContentCipher(Protocol):
    def encrypt(self, purpose: Purpose, row_id: uuid.UUID, plaintext: bytes) -> EncryptedValue:
        """Değeri kendi satırına bağlayarak şifreler.

        row_id başlıkta sohbetin, içerikte mesajın, istek hash'inde ve şikâyet notunda
        cevabın, özette özet satırının kimliğidir.
        """
        ...

    async def decrypt(self, purpose: Purpose, row_id: uuid.UUID, value: EncryptedValue) -> bytes:
        """Değeri açar. Başka bir satırın değeriyse ya da bozuksa DecryptionError verir."""
        ...
