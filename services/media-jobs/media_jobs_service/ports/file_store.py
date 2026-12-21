"""Şifreli dosya baytlarının durduğu depo (ADR 0016). Depo yalnızca şifreli bayt görür.

Gerçek hali adapters/s3_file_store.py'de. Depoya ulaşılamazsa UnavailableError("storage")
fırlatılır.
"""

from typing import Protocol

from media_jobs_service.ports.unavailable import UnavailableError


class FileStoreBusyError(UnavailableError):
    """Depo çağrılarının hepsi dolu, istenen sürede yer açılmadı. Depoya hiç gidilmedi."""

    def __init__(self) -> None:
        super().__init__("storage")


class FileMissingError(Exception):
    """Nesne depoda yok."""


class FileSizeMismatchError(Exception):
    """Nesnenin boyutu satırdakiyle aynı değil. Kesilmiş ya da yer değiştirmiş olabilir."""


class FileStore(Protocol):
    """wait, depo çağrısı için yer beklenecek en uzun süredir (sn). Dolarsa FileStoreBusyError.

    Çağrı bir kez başladıktan sonra çağıran iptal edilse de biter. Süresini depo istemcisinin
    kendi ayarları sınırlar.
    """

    async def put(self, key: str, data: bytes, *, wait: float) -> None: ...

    async def get(self, key: str, expected_size: int, *, wait: float) -> bytes:
        """Nesneyi okur. Boyutu expected_size değilse gövde okunmadan FileSizeMismatchError."""
        ...

    async def delete(self, key: str, *, wait: float) -> None:
        """Olmayan nesneyi silmek başarı sayılır."""
        ...
