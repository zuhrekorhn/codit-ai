"""S3 deposu (adapters/s3_file_store.py), docker'daki SeaweedFS ile.

Depo kapalıysa testler yerelde atlanır, CI'da hata verir (kök conftest.py'deki storage).
"""

import logging
import os
from collections.abc import AsyncIterator
from typing import Any

import pytest

from media_jobs_service.adapters.s3_file_store import S3FileStore, storage_client
from media_jobs_service.adapters.storage_pool import StoragePool
from media_jobs_service.ports.file_store import FileMissingError, FileSizeMismatchError
from media_jobs_service.ports.unavailable import UnavailableError

# Kök conftest.py'deki Storage. mypy bu servisi ayrı incelediği için o tip buradan görünmüyor.
Storage = Any

pytestmark = pytest.mark.anyio


def _store(storage: Storage, pool: StoragePool, **changes: str) -> S3FileStore:
    settings = storage.settings
    assert settings.access_key is not None
    assert settings.secret_key is not None
    options = {
        "endpoint": settings.endpoint,
        "region": settings.region,
        "access_key": settings.access_key.get_secret_value(),
        "secret_key": settings.secret_key.get_secret_value(),
    } | changes
    client = storage_client(addressing_style=settings.addressing_style, **options)
    return S3FileStore(client, settings.bucket, pool)


@pytest.fixture
async def pool() -> AsyncIterator[StoragePool]:
    pool = StoragePool()
    yield pool
    pool.close()


async def test_yazilan_nesne_okunur_ve_silinir(storage: Storage, pool: StoragePool) -> None:
    store, key, data = _store(storage, pool), storage.key("a"), os.urandom(4096)

    await store.put(key, data, wait=1)

    assert await store.get(key, len(data), wait=1) == data
    head = storage.client.head_object(Bucket=storage.bucket, Key=key)
    assert head["ContentType"] == "application/octet-stream"
    assert head.get("Metadata") == {}

    await store.delete(key, wait=1)
    with pytest.raises(FileMissingError):
        await store.get(key, len(data), wait=1)


async def test_boyutu_tutmayan_nesne_okunmaz(storage: Storage, pool: StoragePool) -> None:
    store, key = _store(storage, pool), storage.key("b")
    await store.put(key, b"x" * 100, wait=1)

    for size in (99, 101):
        with pytest.raises(FileSizeMismatchError):
            await store.get(key, size, wait=1)


async def test_olmayan_nesneyi_silmek_basaridir(storage: Storage, pool: StoragePool) -> None:
    await _store(storage, pool).delete(storage.key("yok"), wait=1)


async def test_yanlis_anahtar_hata_log_u_yazar_ve_503_e_doner(
    storage: Storage, pool: StoragePool, caplog: pytest.LogCaptureFixture
) -> None:
    store = _store(storage, pool, secret_key="yanlis-anahtar")

    with pytest.raises(UnavailableError, match="storage"):
        await store.put(storage.key("c"), b"x", wait=1)

    record = next(record for record in caplog.records if record.message == "storage.refused")
    assert record.levelno == logging.ERROR
    assert (record.operation, record.status) == ("put", 403)  # type: ignore[attr-defined]
    assert "yanlis-anahtar" not in caplog.text


async def test_depoya_ulasilamazsa_uyari_yazilir_ve_503_e_doner(
    storage: Storage, pool: StoragePool, caplog: pytest.LogCaptureFixture
) -> None:
    # Bu portta kimse dinlemiyor, bağlantı hemen reddedilir.
    store = _store(storage, pool, endpoint="http://127.0.0.1:9")

    with pytest.raises(UnavailableError, match="storage"):
        await store.get(storage.key("d"), 1, wait=1)

    record = next(record for record in caplog.records if record.message == "storage.unavailable")
    assert record.levelno == logging.WARNING
    assert record.operation == "get"  # type: ignore[attr-defined]


async def test_onekteki_nesneler_sayfa_sayfa_listelenir(
    storage: Storage, pool: StoragePool
) -> None:
    store = _store(storage, pool)
    keys = [storage.key(name) for name in ("a", "b", "c")]
    for key in keys:
        await store.put(key, b"x", wait=1)

    try:
        first = await store.list_page(storage.prefix, after=None, limit=2, wait=1)
        rest = await store.list_page(storage.prefix, after=first[-1].key, limit=2, wait=1)
    finally:
        for key in keys:
            await store.delete(key, wait=1)

    assert [stored.key for stored in first + rest] == keys
    assert all(stored.modified_at.tzinfo is not None for stored in first)
