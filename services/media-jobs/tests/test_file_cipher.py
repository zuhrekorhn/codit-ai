"""Dosya şifreleme (adapters/file_cipher.py)."""

import base64
import dataclasses
import logging
import os
import uuid

import pytest
from codit_platform.aes_gcm import KeyListError
from pydantic import SecretStr

from media_jobs_service.adapters.file_cipher import AesFileCipher
from media_jobs_service.ports.file_cipher import FileUnreadableError, SealedFile
from media_jobs_service.ports.unavailable import UnavailableError

pytestmark = pytest.mark.anyio

KEY_1 = base64.b64encode(b"1" * 32).decode()
KEY_2 = base64.b64encode(b"2" * 32).decode()


def _cipher(value: str) -> AesFileCipher:
    return AesFileCipher(SecretStr(value))


async def test_sifrelenen_dosya_acilir() -> None:
    cipher, file_id, content = _cipher(f"mk2={KEY_2},mk1={KEY_1}"), uuid.uuid4(), os.urandom(1000)

    sealed = await cipher.seal(file_id, content)

    assert len(sealed.content) == cipher.sealed_size(len(content)) == len(content) + 29
    assert content not in sealed.content
    # Dosyanın anahtarı 32 bayt, şifreli hali 61 bayt.
    assert len(sealed.key_encrypted) == 61
    assert sealed.master_key_id == "mk2"
    assert await cipher.open(file_id, sealed) == content


async def test_her_dosyanin_anahtari_ayridir() -> None:
    cipher, file_id = _cipher(f"mk1={KEY_1}"), uuid.uuid4()

    first = await cipher.seal(file_id, b"ayni")
    second = await cipher.seal(file_id, b"ayni")

    assert first.key_encrypted != second.key_encrypted
    assert first.content != second.content


async def test_eski_ana_anahtarla_kilitlenen_dosya_acilir() -> None:
    file_id = uuid.uuid4()
    sealed = await _cipher(f"mk1={KEY_1}").seal(file_id, b"eski")

    assert await _cipher(f"mk2={KEY_2},mk1={KEY_1}").open(file_id, sealed) == b"eski"


async def test_baska_dosyanin_kimligiyle_acilmaz() -> None:
    cipher = _cipher(f"mk1={KEY_1}")
    sealed = await cipher.seal(uuid.uuid4(), b"gizli")

    with pytest.raises(FileUnreadableError):
        await cipher.open(uuid.uuid4(), sealed)


async def test_baska_dosyanin_anahtariyla_acilmaz() -> None:
    cipher, file_id, other_id = _cipher(f"mk1={KEY_1}"), uuid.uuid4(), uuid.uuid4()
    sealed = await cipher.seal(file_id, b"gizli")
    other = await cipher.seal(other_id, b"diger")

    with pytest.raises(FileUnreadableError):
        await cipher.open(file_id, dataclasses.replace(sealed, key_encrypted=other.key_encrypted))


def _flip_last_bit(value: bytes) -> bytes:
    return value[:-1] + bytes([value[-1] ^ 1])


async def test_degistirilen_bayt_acilmaz() -> None:
    cipher, file_id = _cipher(f"mk1={KEY_1}"), uuid.uuid4()
    sealed = await cipher.seal(file_id, b"gizli")
    changed = [
        dataclasses.replace(sealed, content=_flip_last_bit(sealed.content)),
        dataclasses.replace(sealed, key_encrypted=_flip_last_bit(sealed.key_encrypted)),
    ]

    for item in changed:
        with pytest.raises(FileUnreadableError):
            await cipher.open(file_id, item)


async def test_ana_anahtar_ayarda_yoksa_503_ve_hata_log_u(
    caplog: pytest.LogCaptureFixture,
) -> None:
    file_id = uuid.uuid4()
    sealed = await _cipher(f"mk1={KEY_1}").seal(file_id, b"gizli")

    with pytest.raises(UnavailableError, match="master-key"):
        await _cipher(f"mk2={KEY_2}").open(file_id, sealed)

    record = next(r for r in caplog.records if r.message == "files.master_key_missing")
    assert record.levelno == logging.ERROR
    assert record.master_key_id == "mk1"  # type: ignore[attr-defined]


def test_sifreli_dosyanin_repr_i_bayt_gostermez() -> None:
    sealed = SealedFile(content=b"gizli", key_encrypted=b"anahtar", master_key_id="mk1")

    assert "gizli" not in repr(sealed)
    assert "anahtar" not in repr(sealed)


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("", "1. anahtarın kimliği geçersiz"),
        (f"MK={KEY_1}", "1. anahtarın kimliği geçersiz"),
        (f"mk1={KEY_1},mk1={KEY_2}", "2. anahtarın kimliği geçersiz"),
        ("mk1=kisa", "1. anahtar base64 32 bayt değil"),
    ],
)
def test_okunamayan_ayar_servisi_acmaz(value: str, message: str) -> None:
    with pytest.raises(KeyListError) as error:
        _cipher(value)

    assert str(error.value) == f"MEDIA_JOBS_MASTER_KEYS: {message}"
    assert KEY_1 not in str(error.value)
