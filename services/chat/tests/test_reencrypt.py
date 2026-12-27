"""Eski mesajları yeni veri anahtarıyla şifreleme, gerçek PostgreSQL'de."""

import asyncio
import base64
import uuid
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service import rotate_keys
from chat_service.adapters.data_keys import DataKeyCipher, rotate_data_key
from chat_service.adapters.env_master_key import EnvMasterKey
from chat_service.adapters.message_reports import SqlMessageReports
from chat_service.adapters.reencrypt import Reencrypted, reencrypt_old_values
from chat_service.adapters.tables import (
    conversation_summaries,
    conversations,
    message_contents,
    message_reports,
    messages,
)
from chat_service.domain.report import Report
from chat_service.ports.content_cipher import EncryptedValue, Purpose

pytestmark = pytest.mark.anyio
SETTING = "mk1=" + base64.b64encode(b"a" * 32).decode()
MASTER = EnvMasterKey(SecretStr(SETTING))


async def _cipher(engine: AsyncEngine) -> DataKeyCipher:
    cipher = DataKeyCipher(engine, MASTER)
    await cipher.load()
    return cipher


async def _add(engine: AsyncEngine, name: str) -> uuid.UUID:
    """Bir mesajı ve bir özeti olan sohbet yazar. Üçünün kimliği aynıdır."""
    cipher = await _cipher(engine)
    id_ = uuid.uuid4()
    title = cipher.encrypt(Purpose.TITLE, id_, f"{name} başlık".encode())
    body = cipher.encrypt(Purpose.BODY, id_, f"{name} mesaj".encode())
    summary = cipher.encrypt(Purpose.SUMMARY, id_, f"{name} özet".encode())
    async with engine.begin() as connection:
        await connection.execute(
            insert(conversations).values(
                id=id_,
                trial_session_id=uuid.uuid4(),
                title_encrypted=title.ciphertext,
                title_key_id=title.key_id,
            )
        )
        await connection.execute(
            insert(messages).values(
                id=id_, conversation_id=id_, seq=1, role="user", status="completed"
            )
        )
        await connection.execute(
            insert(message_contents).values(
                message_id=id_, body_encrypted=body.ciphertext, key_id=body.key_id
            )
        )
        await connection.execute(
            insert(conversation_summaries).values(
                id=id_,
                conversation_id=id_,
                from_seq=1,
                to_seq=1,
                body_encrypted=summary.ciphertext,
                key_id=summary.key_id,
            )
        )
    return id_


async def _values(engine: AsyncEngine, id_: uuid.UUID) -> dict[Purpose, EncryptedValue]:
    title = select(conversations.c.title_key_id, conversations.c.title_encrypted)
    body = select(message_contents.c.key_id, message_contents.c.body_encrypted)
    summary = select(conversation_summaries.c.key_id, conversation_summaries.c.body_encrypted)
    queries: dict[Purpose, Any] = {
        Purpose.TITLE: title.where(conversations.c.id == id_),
        Purpose.BODY: body.where(message_contents.c.message_id == id_),
        Purpose.SUMMARY: summary.where(conversation_summaries.c.id == id_),
    }
    async with engine.connect() as connection:
        return {
            purpose: EncryptedValue(*(await connection.execute(query)).one())
            for purpose, query in queries.items()
        }


async def _texts(engine: AsyncEngine, id_: uuid.UUID) -> list[str]:
    cipher = await _cipher(engine)
    values = await _values(engine, id_)
    return [(await cipher.decrypt(kind, id_, value)).decode() for kind, value in values.items()]


async def test_eski_degerler_yeni_anahtara_gecer_ve_metin_ayni_kalir(engine: AsyncEngine) -> None:
    ids = [await _add(engine, f"{number}.") for number in range(5)]
    new_key = await rotate_data_key(engine, MASTER)
    fresh = await _add(engine, "yeni")
    untouched = await _values(engine, fresh)

    result = await reencrypt_old_values(engine, await _cipher(engine), batch_size=2)

    assert result == Reencrypted(changed=15, unreadable=0, remaining=0)
    for number, id_ in enumerate(ids):
        assert {value.key_id for value in (await _values(engine, id_)).values()} == {new_key}
        expected = [f"{number}. başlık", f"{number}. mesaj", f"{number}. özet"]
        assert await _texts(engine, id_) == expected
    # Zaten yeni anahtarla yazılmış değer yeniden yazılmaz.
    assert await _values(engine, fresh) == untouched
    again = await reencrypt_old_values(engine, await _cipher(engine))
    assert again == Reencrypted(changed=0, unreadable=0, remaining=0)


async def test_sikayetin_notu_da_yeni_anahtara_gecer(engine: AsyncEngine) -> None:
    with_note, without_note = await _add(engine, "notlu"), await _add(engine, "notsuz")
    reports = SqlMessageReports(engine, await _cipher(engine))
    await reports.add(with_note, Report("other", "Kötü cevap"))
    await reports.add(without_note, Report("harmful", None))
    new_key = await rotate_data_key(engine, MASTER)

    result = await reencrypt_old_values(engine, await _cipher(engine))

    # İki sohbetin üçer değeri ve tek not. Notsuz şikâyet kalan iş sayılmaz.
    assert result == Reencrypted(changed=7, unreadable=0, remaining=0)
    query = select(message_reports.c.note_key_id, message_reports.c.note_encrypted)
    async with engine.connect() as connection:
        rows = await connection.execute(query.where(message_reports.c.message_id == with_note))
        note = EncryptedValue(*rows.one())
    assert note.key_id == new_key
    cipher = await _cipher(engine)
    assert (await cipher.decrypt(Purpose.REPORT_NOTE, with_note, note)).decode() == "Kötü cevap"


async def test_acilamayan_satir_isi_durdurmaz_ve_oldugu_gibi_kalir(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    broken, healthy = await _add(engine, "bozuk"), await _add(engine, "sağlam")
    async with engine.begin() as connection:
        await connection.execute(
            update(message_contents)
            .where(message_contents.c.message_id == broken)
            .values(body_encrypted=b"bozuk")
        )
    before = (await _values(engine, broken))[Purpose.BODY]
    await rotate_data_key(engine, MASTER)

    result = await reencrypt_old_values(engine, await _cipher(engine), batch_size=1)

    assert result == Reencrypted(changed=5, unreadable=1, remaining=1)
    assert (await _values(engine, broken))[Purpose.BODY] == before
    assert (await _texts(engine, healthy))[1] == "sağlam mesaj"
    [record] = [one for one in caplog.records if one.message == "reencrypt.unreadable"]
    assert record.__dict__["row_id"] == str(broken)


async def test_o_sirada_degisen_basligin_uzerine_yazilmaz(engine: AsyncEngine) -> None:
    busy, other = await _add(engine, "meşgul"), await _add(engine, "öteki")
    await rotate_data_key(engine, MASTER)
    cipher = await _cipher(engine)
    title = cipher.encrypt(Purpose.TITLE, busy, "değişti".encode())

    async with engine.begin() as connection:
        await connection.execute(
            update(conversations)
            .where(conversations.c.id == busy)
            .values(title_encrypted=title.ciphertext, title_key_id=title.key_id)
        )
        # Başlığı değiştiren işlem bitmedi. Komut onu beklemez, öteki satırlara geçer.
        result = await asyncio.wait_for(reencrypt_old_values(engine, cipher), timeout=10)
        assert result == Reencrypted(changed=5, unreadable=0, remaining=1)

    result = await reencrypt_old_values(engine, cipher)
    assert result == Reencrypted(changed=0, unreadable=0, remaining=0)
    assert (await _texts(engine, busy))[0] == "değişti"
    assert (await _texts(engine, other))[0] == "öteki başlık"


async def test_yarida_kesilen_is_kaldigi_yerden_surer(engine: AsyncEngine) -> None:
    for number in range(4):
        await _add(engine, str(number))
    await rotate_data_key(engine, MASTER)

    class Stopping(DataKeyCipher):
        calls = 0

        async def decrypt(self, *args: Any) -> bytes:
            self.calls += 1
            if self.calls == 6:
                raise KeyboardInterrupt
            return await super().decrypt(*args)

    stopping = Stopping(engine, MASTER)
    await stopping.load()
    with pytest.raises(KeyboardInterrupt):
        await reencrypt_old_values(engine, stopping, batch_size=2)

    # İlk iki parça (4 değer) kaydedildi, yarım kalan üçüncü geri alındı.
    result = await reencrypt_old_values(engine, await _cipher(engine), batch_size=2)
    assert result == Reencrypted(changed=8, unreadable=0, remaining=0)


async def test_anahtar_o_sirada_yeniden_degisirse_durur_ve_kalani_bildirir(
    engine: AsyncEngine,
) -> None:
    await _add(engine, "bir")
    await rotate_data_key(engine, MASTER)
    outdated = await _cipher(engine)
    newest = await rotate_data_key(engine, MASTER)
    id_ = await _add(engine, "yeni")

    result = await reencrypt_old_values(engine, outdated)

    assert result == Reencrypted(changed=0, unreadable=0, remaining=3)
    # En yeni anahtarla yazılan değer eski anahtara geri dönmez.
    assert {value.key_id for value in (await _values(engine, id_)).values()} == {newest}


async def test_komut_isi_bitirmezse_hata_koduyla_biter(
    monkeypatch: pytest.MonkeyPatch, engine: AsyncEngine, empty_database_url: str
) -> None:
    monkeypatch.setenv("CHAT_DATABASE_URL", empty_database_url)
    monkeypatch.setenv("CHAT_MASTER_KEYS", SETTING)
    id_ = await _add(engine, "bir")
    await asyncio.to_thread(rotate_keys.main, ["data-key"])
    await asyncio.to_thread(rotate_keys.main, ["messages"])
    assert await _texts(engine, id_) == ["bir başlık", "bir mesaj", "bir özet"]

    async with engine.begin() as connection:
        await connection.execute(update(message_contents).values(body_encrypted=b"bozuk"))
    await asyncio.to_thread(rotate_keys.main, ["data-key"])
    with pytest.raises(SystemExit) as stopped:
        await asyncio.to_thread(rotate_keys.main, ["messages"])
    assert stopped.value.code == 1
