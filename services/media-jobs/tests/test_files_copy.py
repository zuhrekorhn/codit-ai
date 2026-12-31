"""Dosyaların yedeğini Docker'daki depoyla dener: kopyala, sil, geri yükle."""

import io
import secrets
import tarfile
from typing import Any

import pytest

from media_jobs_service.files_copy import load_files, save_files

# Kök conftest.py'deki Storage. mypy bu servisi ayrı incelediği için o tip buradan görünmüyor.
Storage = Any


def _save(storage: Storage, page: int = 1000) -> bytes:
    out = io.BytesIO()
    save_files(storage.client, storage.bucket, out, prefix=storage.prefix, page=page)
    return out.getvalue()


def test_silinen_dosyalar_yedekten_ayni_adla_geri_gelir(storage: Storage) -> None:
    files = {storage.key(f"dosya-{n}"): secrets.token_bytes(1000 + n) for n in range(5)}
    for key, body in files.items():
        storage.client.put_object(Bucket=storage.bucket, Key=key, Body=body)

    # Sayfa boyu dosya sayısından küçük, liste birkaç istekte tamamlanır.
    saved = _save(storage, page=2)
    for key in files:
        storage.client.delete_object(Bucket=storage.bucket, Key=key)

    assert load_files(storage.client, storage.bucket, io.BytesIO(saved)) == 5
    for key, body in files.items():
        response = storage.client.get_object(Bucket=storage.bucket, Key=key)
        assert response["Body"].read() == body
        assert response["ContentType"] == "application/octet-stream"
    # Yarıda kalan yükleme baştan çalıştırılabilir.
    assert load_files(storage.client, storage.bucket, io.BytesIO(saved)) == 5


def test_hic_dosya_yokken_de_yedek_alinir(storage: Storage) -> None:
    saved = _save(storage)

    assert load_files(storage.client, storage.bucket, io.BytesIO(saved)) == 0


def test_kopyalarken_silinen_dosya_atlanir(
    storage: Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = storage.key("silinecek")
    storage.client.put_object(Bucket=storage.bucket, Key=key, Body=b"x")
    listing = storage.client.list_objects_v2(Bucket=storage.bucket, Prefix=storage.prefix)
    storage.client.delete_object(Bucket=storage.bucket, Key=key)
    monkeypatch.setattr(storage.client, "list_objects_v2", lambda **_: listing)

    assert load_files(storage.client, storage.bucket, io.BytesIO(_save(storage))) == 0


def test_yarim_kalan_yedek_hata_verir(storage: Storage) -> None:
    storage.client.put_object(Bucket=storage.bucket, Key=storage.key("a"), Body=b"x" * 50_000)

    with pytest.raises(tarfile.ReadError):
        load_files(storage.client, storage.bucket, io.BytesIO(_save(storage)[:20_000]))
