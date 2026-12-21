"""AES-256-GCM ile dosya şifreleme (ports/file_cipher.py'nin gerçek hali).

Ana anahtarlar MEDIA_JOBS_MASTER_KEYS ayarından okunur: "kimlik=anahtar", birden fazlaysa
virgülle ayrılır, anahtar base64 yazılmış 32 bayttır. İlk anahtar yeni dosyaları kilitler,
diğerleri yalnızca eski dosyaları açmak için durur.

20 MiB'lık bir dosyayı şifrelemek ~20 ms sürüyor. İş olay döngüsünü durdurmasın diye
thread'de yapılır.
"""

import asyncio
import logging
import uuid

from codit_platform.aes_gcm import SEALED_OVERHEAD, OpenError, new_key, parse_key_list, seal, unseal
from pydantic import SecretStr

from media_jobs_service.ports.file_cipher import FileUnreadableError, SealedFile
from media_jobs_service.ports.unavailable import UnavailableError

logger = logging.getLogger(__name__)

SETTING = "MEDIA_JOBS_MASTER_KEYS"


class AesFileCipher:
    def __init__(self, master_keys: SecretStr) -> None:
        """Ayar okunamazsa servis açılmaz (KeyListError). Hata metni anahtarın değerini taşımaz."""
        self._keys = parse_key_list(master_keys.get_secret_value(), SETTING)
        self._current_id = next(iter(self._keys))

    def sealed_size(self, size: int) -> int:
        return size + SEALED_OVERHEAD

    async def seal(self, file_id: uuid.UUID, content: bytes) -> SealedFile:
        return await asyncio.to_thread(self._seal, file_id, content)

    async def open(self, file_id: uuid.UUID, sealed: SealedFile) -> bytes:
        master_key = self._keys.get(sealed.master_key_id)
        if master_key is None:
            # Anahtar ayardan erken çıkarılmış. Dosya bozuk değil, ayar düzelince açılır.
            logger.error(
                "files.master_key_missing",
                extra={"file_id": str(file_id), "master_key_id": sealed.master_key_id},
            )
            raise UnavailableError("master-key")
        return await asyncio.to_thread(_open, master_key, file_id, sealed)

    def _seal(self, file_id: uuid.UUID, content: bytes) -> SealedFile:
        file_key = new_key()
        return SealedFile(
            content=seal(file_key, content, _content_context(file_id)),
            key_encrypted=seal(self._keys[self._current_id], file_key, _key_context(file_id)),
            master_key_id=self._current_id,
        )


def _open(master_key: bytes, file_id: uuid.UUID, sealed: SealedFile) -> bytes:
    try:
        file_key = unseal(master_key, sealed.key_encrypted, _key_context(file_id))
        return unseal(file_key, sealed.content, _content_context(file_id))
    except OpenError:
        raise FileUnreadableError from None


def _content_context(file_id: uuid.UUID) -> str:
    return f"file:{file_id}"


def _key_context(file_id: uuid.UUID) -> str:
    return f"file-key:{file_id}"
