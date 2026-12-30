"""Veri anahtarını ve ana anahtarı değiştirme, gerçek PostgreSQL'de."""

import asyncio
import base64
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

import pytest
from codit_platform.db import create_engine
from pydantic import SecretStr
from sqlalchemy import Row, select
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service import rotate_keys
from chat_service.adapters.data_keys import DataKeyCipher, rewrap_data_keys, rotate_data_key
from chat_service.adapters.env_master_key import EnvMasterKey
from chat_service.adapters.tables import data_keys, metadata
from chat_service.ports.content_cipher import Purpose
from chat_service.ports.master_key import MasterKeyError, WrappedKey

pytestmark = pytest.mark.anyio
ROW = uuid.uuid4()
OLD = "mk1=" + base64.b64encode(b"a" * 32).decode()
NEW = "mk2=" + base64.b64encode(b"b" * 32).decode()
WRONG = "mk1=" + base64.b64encode(b"c" * 32).decode()


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


def _master(setting: str) -> EnvMasterKey:
    return EnvMasterKey(SecretStr(setting))


async def _loaded(engine: AsyncEngine, setting: str = OLD) -> DataKeyCipher:
    cipher = DataKeyCipher(engine, _master(setting))
    await cipher.load()
    return cipher


async def _rows(engine: AsyncEngine) -> list[Row[Any]]:
    async with engine.connect() as connection:
        return list((await connection.execute(select(data_keys))).all())


async def test_yeni_mesajlar_yeni_anahtarla_sifrelenir_eskiler_acilir(engine: AsyncEngine) -> None:
    running = await _loaded(engine)
    old = running.encrypt(Purpose.BODY, ROW, b"eski")

    new_id = await rotate_data_key(engine, _master(OLD))

    restarted = await _loaded(engine)
    new = restarted.encrypt(Purpose.BODY, ROW, b"yeni")
    assert new.key_id == new_id != old.key_id
    assert await restarted.decrypt(Purpose.BODY, ROW, old) == b"eski"
    # Henüz yeniden başlatılmamış kopya da yeni mesajı okuyabilir.
    assert await running.decrypt(Purpose.BODY, ROW, new) == b"yeni"
    assert {row.id: row.status for row in await _rows(engine)} == {
        old.key_id: "retired",
        new_id: "active",
    }


class SlowMasterKey(EnvMasterKey):
    """Kilitlemeyi geciktirir, böylece aynı anda başlayan komutlar gerçekten üst üste biner."""

    async def wrap(self, data_key_id: str, data_key: bytes) -> WrappedKey:
        await asyncio.sleep(0.2)
        return await super().wrap(data_key_id, data_key)


async def test_ayni_anda_calisan_komutlar_sirayla_degistirir(engine: AsyncEngine) -> None:
    await _loaded(engine)
    master_key = SlowMasterKey(SecretStr(OLD))

    new_ids = await asyncio.gather(*(rotate_data_key(engine, master_key) for _ in range(3)))

    rows = await _rows(engine)
    # Her komutun döndüğü anahtar gerçekten kaydedilmiş olmalı.
    assert set(new_ids) < {row.id for row in rows}
    assert sorted(row.status for row in rows) == ["active", "retired", "retired", "retired"]


async def test_yanlis_ana_anahtarla_veri_anahtari_degismez(engine: AsyncEngine) -> None:
    await _loaded(engine)
    before = await _rows(engine)

    with pytest.raises(MasterKeyError):
        await rotate_data_key(engine, _master(WRONG))

    assert await _rows(engine) == before


async def test_ana_anahtar_degisince_mesajlara_dokunulmaz(engine: AsyncEngine) -> None:
    value = (await _loaded(engine)).encrypt(Purpose.BODY, ROW, b"metin")
    await rotate_data_key(engine, _master(OLD))

    assert await rewrap_data_keys(engine, _master(f"{NEW},{OLD}")) == 2

    # Eski ana anahtar artık ayarda olmasa da eski mesaj açılır.
    assert await (await _loaded(engine, NEW)).decrypt(Purpose.BODY, ROW, value) == b"metin"
    assert {row.master_key_id for row in await _rows(engine)} == {"mk2"}
    assert await rewrap_data_keys(engine, _master(NEW)) == 0


async def test_bir_anahtar_acilmazsa_hicbirinin_kilidi_degismez(engine: AsyncEngine) -> None:
    await _loaded(engine)
    await rotate_data_key(engine, _master(f"{NEW},{OLD}"))
    before = await _rows(engine)
    assert {row.master_key_id for row in before} == {"mk1", "mk2"}

    with pytest.raises(MasterKeyError):
        await rewrap_data_keys(engine, _master(f"{NEW.replace('mk2', 'mk3')},{OLD}"))

    assert await _rows(engine) == before


async def test_komut_ayarlari_okuyup_anahtari_degistirir(
    monkeypatch: pytest.MonkeyPatch, engine: AsyncEngine, empty_database_url: str
) -> None:
    monkeypatch.setenv("CHAT_DATABASE_URL", empty_database_url)
    monkeypatch.setenv("CHAT_MASTER_KEYS", OLD)
    await _loaded(engine)

    await asyncio.to_thread(rotate_keys.main, ["data-key"])
    monkeypatch.setenv("CHAT_MASTER_KEYS", f"{NEW},{OLD}")
    await asyncio.to_thread(rotate_keys.main, ["master-key"])

    assert [row.master_key_id for row in await _rows(engine)] == ["mk2", "mk2"]


async def test_az_yetkili_kullanici_anahtarlari_degistirir(
    migrate_for_app: Callable[[str], str],
) -> None:
    """Komut tabloyu kilitler. Kilit, tablonun sahibi olmayan kullanıcıda ayrıca yetki ister."""
    engine = create_engine(await asyncio.to_thread(migrate_for_app, "chat"))
    await _loaded(engine)

    await rotate_data_key(engine, _master(OLD))
    await rewrap_data_keys(engine, _master(f"{NEW},{OLD}"))

    assert [row.master_key_id for row in await _rows(engine)] == ["mk2", "mk2"]
    await engine.dispose()
