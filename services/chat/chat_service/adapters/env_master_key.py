"""Ana anahtarı ayarlardan (CHAT_MASTER_KEYS) alan adapter (ports/master_key.py'nin gerçek hali).

Biçim: "kimlik=anahtar", birden fazlaysa virgülle ayrılır. Anahtar, base64 yazılmış 32 bayttır.
İlk anahtar yeni veri anahtarlarını kilitler. Diğerleri yalnızca eski kilitleri açmak için durur.
"""

import base64
import binascii
import re

from pydantic import SecretStr

from chat_service.adapters.aes_gcm import KEY_BYTES, OpenError, seal, unseal
from chat_service.ports.master_key import MasterKeyError, WrappedKey

_KEY_ID = re.compile(r"[a-z0-9-]+")


class EnvMasterKey:
    def __init__(self, setting: SecretStr) -> None:
        self._keys = _parse(setting.get_secret_value())
        self._current_id = next(iter(self._keys))

    async def wrap(self, data_key_id: str, data_key: bytes) -> WrappedKey:
        sealed = seal(self._keys[self._current_id], data_key, _context(data_key_id))
        return WrappedKey(self._current_id, sealed)

    async def unwrap(self, data_key_id: str, wrapped: WrappedKey) -> bytes:
        key = self._keys.get(wrapped.master_key_id)
        if key is None:
            raise MasterKeyError(
                f"{data_key_id} anahtarını kilitleyen ana anahtar ({wrapped.master_key_id})"
                " CHAT_MASTER_KEYS'te yok"
            )
        try:
            return unseal(key, wrapped.ciphertext, _context(data_key_id))
        except OpenError as error:
            raise MasterKeyError(
                f"{data_key_id} anahtarı {wrapped.master_key_id} ana anahtarıyla açılmıyor"
            ) from error


def _context(data_key_id: str) -> str:
    return f"data-key:{data_key_id}"


def _parse(value: str) -> dict[str, bytes]:
    # Hata metinleri anahtarın değerini taşımaz, yalnızca kaçıncı anahtar olduğunu söyler.
    keys: dict[str, bytes] = {}
    for position, item in enumerate(value.split(","), start=1):
        key_id, _, encoded = item.strip().partition("=")
        if not _KEY_ID.fullmatch(key_id) or key_id in keys:
            raise MasterKeyError(f"CHAT_MASTER_KEYS: {position}. anahtarın kimliği geçersiz")
        try:
            key = base64.b64decode(encoded, validate=True)
        except binascii.Error:
            key = b""
        if len(key) != KEY_BYTES:
            raise MasterKeyError(f"CHAT_MASTER_KEYS: {position}. anahtar base64 32 bayt değil")
        keys[key_id] = key
    return keys
