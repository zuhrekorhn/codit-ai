"""AES-256-GCM ile şifreleme. Yöntem metni gizler ve değiştirilip değiştirilmediğini de denetler.

Şifreli değerin düzeni: 1 bayt sürüm, 12 bayt nonce, sonra şifreli metin ve 16 baytlık doğrulama
etiketi. Sürüm, yöntem ileride değişirse eski değerlerin nasıl açılacağını söyler.

chat sohbet anahtarlarını, media-jobs dosyaları bununla şifreler (ADR 0015, ADR 0016). Düzen
değişirse iki servisin var olan verisi de açılmaz, bu yüzden sürüm baytı artırılmadan değişmez.
"""

import base64
import binascii
import os
import re

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

KEY_BYTES = 32
_VERSION = b"\x01"
_NONCE_BYTES = 12
_TAG_BYTES = 16
# Şifreli değer açık halinden bu kadar uzundur: sürüm, nonce ve etiket.
SEALED_OVERHEAD = len(_VERSION) + _NONCE_BYTES + _TAG_BYTES

_KEY_ID = re.compile(r"[a-z0-9-]+")


class OpenError(Exception):
    """Değer açılamadı: anahtar yanlış, değer bozuk ya da context farklı."""


class KeyListError(ValueError):
    """Ana anahtar listesi okunamadı. Metin anahtarın değerini taşımaz."""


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


def parse_key_list(value: str, setting: str) -> dict[str, bytes]:
    """Ana anahtar ayarını okur: "kimlik=anahtar", birden fazlaysa virgülle ayrılır.

    Anahtar base64 yazılmış 32 bayttır. Sıra korunur: ilk anahtar yeni değerleri kilitler,
    diğerleri yalnızca eski kilitleri açmak için durur. Hata metni ayarın adını ve anahtarın
    kaçıncı olduğunu söyler, değerini söylemez.
    """
    keys: dict[str, bytes] = {}
    for position, item in enumerate(value.split(","), start=1):
        key_id, _, encoded = item.strip().partition("=")
        if not _KEY_ID.fullmatch(key_id) or key_id in keys:
            raise KeyListError(f"{setting}: {position}. anahtarın kimliği geçersiz")
        try:
            key = base64.b64decode(encoded, validate=True)
        except binascii.Error:
            key = b""
        if len(key) != KEY_BYTES:
            raise KeyListError(f"{setting}: {position}. anahtar base64 32 bayt değil")
        keys[key_id] = key
    return keys
