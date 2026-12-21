"""Ana anahtarı ayarlardan (CHAT_MASTER_KEYS) alan adapter (ports/master_key.py'nin gerçek hali).

Biçim: "kimlik=anahtar", birden fazlaysa virgülle ayrılır. Anahtar, base64 yazılmış 32 bayttır.
İlk anahtar yeni veri anahtarlarını kilitler. Diğerleri yalnızca eski kilitleri açmak için durur.
"""

from codit_platform.aes_gcm import KeyListError, OpenError, parse_key_list, seal, unseal
from pydantic import SecretStr

from chat_service.ports.master_key import MasterKeyError, WrappedKey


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
    try:
        return parse_key_list(value, "CHAT_MASTER_KEYS")
    except KeyListError as error:
        raise MasterKeyError(str(error)) from None
