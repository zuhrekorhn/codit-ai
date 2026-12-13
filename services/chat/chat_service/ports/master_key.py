"""Ana anahtar: veri anahtarlarını kilitler ve açar (ADR 0009).

Gerçek hali adapters/env_master_key.py'de.
Ana anahtarın kendisi bu arayüzden hiç çıkmaz. KMS de anahtarını vermez, yalnızca kilitleme ve
açma işini yapar. Bu yüzden KMS'e geçince yalnızca yeni bir adapter yazılır.
"""

from dataclasses import dataclass, field
from typing import Protocol


class MasterKeyError(Exception):
    """Ana anahtar eksik, bozuk ya da bu veri anahtarını açmıyor."""


@dataclass(frozen=True)
class WrappedKey:
    """Ana anahtarla kilitlenmiş veri anahtarı."""

    master_key_id: str
    ciphertext: bytes = field(repr=False)


class MasterKey(Protocol):
    async def wrap(self, data_key_id: str, data_key: bytes) -> WrappedKey:
        """Veri anahtarını geçerli ana anahtarla kilitler."""
        ...

    async def unwrap(self, data_key_id: str, wrapped: WrappedKey) -> bytes:
        """Veri anahtarını açar. Açılmazsa MasterKeyError verir."""
        ...
