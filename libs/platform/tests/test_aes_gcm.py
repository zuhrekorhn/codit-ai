"""AES-256-GCM: şifreleme, açma ve ana anahtar listesinin okunması."""

import base64

import pytest
from codit_platform.aes_gcm import (
    KEY_BYTES,
    SEALED_OVERHEAD,
    KeyListError,
    OpenError,
    new_key,
    parse_key_list,
    seal,
    unseal,
)

KEY = b"k" * KEY_BYTES


def _encoded(key: bytes) -> str:
    return base64.b64encode(key).decode()


def test_sifrelenen_deger_ayni_anahtar_ve_contextle_acilir() -> None:
    sealed = seal(KEY, b"gizli", "file:1")

    assert b"gizli" not in sealed
    assert unseal(KEY, sealed, "file:1") == b"gizli"


@pytest.mark.parametrize("size", [0, 1, 1000])
def test_sifreli_deger_acik_halinden_sabit_payla_uzundur(size: int) -> None:
    # media-jobs depodaki nesnenin boyutunu bu payla denetler (ADR 0016).
    assert len(seal(KEY, b"x" * size, "file:1")) == size + SEALED_OVERHEAD == size + 29


def test_ayni_deger_her_seferinde_farkli_sifrelenir() -> None:
    assert seal(KEY, b"gizli", "file:1") != seal(KEY, b"gizli", "file:1")


def test_baska_contextle_ya_da_anahtarla_acilmaz() -> None:
    sealed = seal(KEY, b"gizli", "file:1")

    with pytest.raises(OpenError):
        unseal(KEY, sealed, "file:2")
    with pytest.raises(OpenError):
        unseal(new_key(), sealed, "file:1")


def test_bozuk_kesik_ya_da_tanimayan_surumdeki_deger_acilmaz() -> None:
    sealed = seal(KEY, b"gizli", "file:1")
    tampered = sealed[:-1] + bytes([sealed[-1] ^ 1])

    for value in (tampered, sealed[:5], b"", b"\x02" + sealed[1:]):
        with pytest.raises(OpenError):
            unseal(KEY, value, "file:1")


def test_yeni_anahtar_32_bayt_ve_her_seferinde_farkli() -> None:
    assert len(new_key()) == KEY_BYTES
    assert new_key() != new_key()


def test_anahtar_listesi_sirasini_korur() -> None:
    value = f"mk2={_encoded(b'b' * 32)}, mk1={_encoded(KEY)}"

    keys = parse_key_list(value, "MEDIA_JOBS_MASTER_KEYS")

    assert list(keys) == ["mk2", "mk1"]
    assert keys["mk1"] == KEY


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("", "1. anahtarın kimliği geçersiz"),
        (f"MK={_encoded(KEY)}", "1. anahtarın kimliği geçersiz"),
        (f"mk1={_encoded(KEY)},mk1={_encoded(KEY)}", "2. anahtarın kimliği geçersiz"),
        ("mk1=degil-base64", "1. anahtar base64 32 bayt değil"),
        (f"mk1={_encoded(b'k' * 16)}", "1. anahtar base64 32 bayt değil"),
    ],
)
def test_bozuk_anahtar_listesi_ayarin_adiyla_reddedilir(value: str, message: str) -> None:
    with pytest.raises(KeyListError, match=f"^MEDIA_JOBS_MASTER_KEYS: {message}$") as error:
        parse_key_list(value, "MEDIA_JOBS_MASTER_KEYS")

    # Hata metni anahtarın değerini taşımaz.
    assert _encoded(KEY) not in str(error.value)
