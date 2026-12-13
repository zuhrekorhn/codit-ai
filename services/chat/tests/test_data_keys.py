"""Başlığın ve mesaj içeriğinin şifrelenmesi, gerçek PostgreSQL'de duran veri anahtarlarıyla."""

import asyncio
import base64
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from codit_platform.db import create_engine
from pydantic import SecretStr
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.env_master_key import EnvMasterKey
from chat_service.adapters.tables import conversations, data_keys, metadata
from chat_service.ports.content_cipher import DecryptionError, EncryptedValue, Purpose
from chat_service.ports.master_key import MasterKeyError

pytestmark = pytest.mark.anyio
ROW = uuid.uuid4()
TEXT = "Ayşe'nin gizli sorusu".encode()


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


def _cipher(engine: AsyncEngine, secret: bytes = b"a") -> DataKeyCipher:
    setting = "mk1=" + base64.b64encode(secret * 32).decode()
    return DataKeyCipher(engine, EnvMasterKey(SecretStr(setting)))


async def _loaded(engine: AsyncEngine) -> DataKeyCipher:
    cipher = _cipher(engine)
    await cipher.load()
    return cipher


async def test_baslik_veritabaninda_okunamaz_ama_servis_acar(engine: AsyncEngine) -> None:
    title = (await _loaded(engine)).encrypt(Purpose.TITLE, ROW, TEXT)
    async with engine.begin() as connection:
        await connection.execute(
            insert(conversations).values(
                id=ROW,
                trial_session_id=uuid.uuid4(),
                title_encrypted=title.ciphertext,
                title_key_id=title.key_id,
            )
        )
        stored = (await connection.execute(select(conversations))).one()
    assert b"gizli" not in stored.title_encrypted

    # Yeniden açılan servis aynı başlığı veritabanındaki anahtarla açar.
    value = EncryptedValue(stored.title_key_id, stored.title_encrypted)
    assert await (await _loaded(engine)).decrypt(Purpose.TITLE, ROW, value) == TEXT

    with pytest.raises(IntegrityError, match="fk_tbl_conversations_title_key_id"):
        async with engine.begin() as connection:
            await connection.execute(delete(data_keys))


async def test_ayni_metin_her_seferinde_farkli_sifrelenir(engine: AsyncEngine) -> None:
    cipher = await _loaded(engine)

    first = cipher.encrypt(Purpose.BODY, ROW, TEXT)
    assert first.ciphertext != cipher.encrypt(Purpose.BODY, ROW, TEXT).ciphertext


async def test_degistirilen_ya_da_tasinan_deger_acilmaz(engine: AsyncEngine) -> None:
    cipher = await _loaded(engine)
    value = cipher.encrypt(Purpose.BODY, ROW, TEXT)
    sealed = value.ciphertext
    changed = [sealed[:-1] + bytes([sealed[-1] ^ 1]), b"\x02" + sealed[1:], sealed[:5], b""]

    with pytest.raises(DecryptionError):
        await cipher.decrypt(Purpose.BODY, uuid.uuid4(), value)
    with pytest.raises(DecryptionError):
        await cipher.decrypt(Purpose.TITLE, ROW, value)
    for ciphertext in changed:
        with pytest.raises(DecryptionError):
            await cipher.decrypt(Purpose.BODY, ROW, EncryptedValue(value.key_id, ciphertext))
    with pytest.raises(DecryptionError, match="dk-yok"):
        await cipher.decrypt(Purpose.BODY, ROW, EncryptedValue("dk-yok", sealed))


async def test_ayni_anda_acilan_kopyalar_tek_anahtar_olusturur(engine: AsyncEngine) -> None:
    ciphers = [_cipher(engine) for _ in range(5)]
    await asyncio.gather(*(cipher.load() for cipher in ciphers))

    async with engine.connect() as connection:
        count = await connection.execute(select(func.count()).select_from(data_keys))
    assert count.scalar_one() == 1
    value = ciphers[0].encrypt(Purpose.BODY, ROW, TEXT)
    assert await ciphers[4].decrypt(Purpose.BODY, ROW, value) == TEXT


async def test_yanlis_ana_anahtarla_servis_acilmaz_ve_yeni_anahtar_olusmaz(
    engine: AsyncEngine,
) -> None:
    await _loaded(engine)

    with pytest.raises(MasterKeyError):
        await _cipher(engine, b"b").load()
    async with engine.connect() as connection:
        assert len((await connection.execute(select(data_keys))).all()) == 1


async def test_yanlis_ana_anahtar_etkin_anahtar_yokken_de_kayit_birakmaz(
    engine: AsyncEngine,
) -> None:
    await _loaded(engine)
    async with engine.begin() as connection:
        await connection.execute(update(data_keys).values(status="retired", retired_at=func.now()))

    with pytest.raises(MasterKeyError):
        await _cipher(engine, b"b").load()
    # Doğru ana anahtar geri konunca servis açılır.
    await _loaded(engine)


async def test_calisirken_eklenen_anahtar_yeniden_baslatmadan_okunur(engine: AsyncEngine) -> None:
    running = await _loaded(engine)
    old = running.encrypt(Purpose.BODY, ROW, TEXT)
    async with engine.begin() as connection:
        await connection.execute(update(data_keys).values(status="retired", retired_at=func.now()))
    restarted = await _loaded(engine)
    new = restarted.encrypt(Purpose.BODY, ROW, TEXT)

    assert new.key_id != old.key_id
    assert await running.decrypt(Purpose.BODY, ROW, new) == TEXT
    assert await restarted.decrypt(Purpose.BODY, ROW, old) == TEXT


async def test_anahtarlar_yuklenmeden_sifrelenmez(engine: AsyncEngine) -> None:
    with pytest.raises(RuntimeError, match="load"):
        _cipher(engine).encrypt(Purpose.BODY, ROW, TEXT)
