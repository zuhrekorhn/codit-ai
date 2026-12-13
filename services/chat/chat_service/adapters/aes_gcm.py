"""AES-256-GCM ile şifreleme. Yöntem metni gizler ve değiştirilip değiştirilmediğini de denetler.

Şifreli değerin düzeni: 1 bayt sürüm, 12 bayt nonce, sonra şifreli metin ve 16 baytlık doğrulama
etiketi. Sürüm, yöntem ileride değişirse eski değerlerin nasıl açılacağını söyler.
"""

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

KEY_BYTES = 32
_VERSION = b"\x01"
_NONCE_BYTES = 12


class OpenError(Exception):
    """Değer açılamadı: anahtar yanlış, değer bozuk ya da context farklı."""


def new_key() -> bytes:
    return AESGCM.generate_key(bit_length=KEY_BYTES * 8)


def seal(key: bytes, plaintext: bytes, context: str) -> bytes:
    """Metni şifreler. context gizlenmez, ama değer yalnızca aynı context'le açılır."""
    # Nonce her şifrelemede yeniden üretilir. Aynı anahtarla iki kez kullanılırsa
    # AES-GCM güvenli olmaz.
    nonce = os.urandom(_NONCE_BYTES)
    return _VERSION + nonce + AESGCM(key).encrypt(nonce, plaintext, context.encode())


def unseal(key: bytes, sealed: bytes, context: str) -> bytes:
    if sealed[:1] != _VERSION:
        raise OpenError("Şifreli değerin sürümü tanınmıyor")
    nonce, ciphertext = sealed[1 : 1 + _NONCE_BYTES], sealed[1 + _NONCE_BYTES :]
    try:
        return AESGCM(key).decrypt(nonce, ciphertext, context.encode())
    # ValueError: değer bir nonce'tan bile kısa.
    except (InvalidTag, ValueError) as error:
        raise OpenError("Şifreli değer açılamadı") from error
