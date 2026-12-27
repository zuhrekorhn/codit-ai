"""Veri anahtarlarıyla şifreleme (ports/content_cipher.py arayüzünün gerçek hali).

Veri anahtarları tbl_data_keys tablosunda ana anahtarla kilitli durur. Servis açılırken hepsi
açılır ve yalnızca bellekte tutulur. Biri bile açılmazsa servis açılmaz.
"""

import uuid

from codit_platform.aes_gcm import OpenError, new_key, seal, unseal
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from chat_service.adapters.tables import data_keys
from chat_service.ports.content_cipher import DecryptionError, EncryptedValue, Purpose
from chat_service.ports.master_key import MasterKey, WrappedKey


class DataKeyCipher:
    """Kullanmadan önce load() çağrılır."""

    def __init__(self, engine: AsyncEngine, master_key: MasterKey) -> None:
        self._engine = engine
        self._master_key = master_key
        self._keys: dict[str, bytes] = {}
        self._active_id: str | None = None

    @property
    def active_key_id(self) -> str | None:
        """encrypt()'in kullandığı anahtar. Anahtar değiştiyse load()'a kadar eskisidir."""
        return self._active_id

    async def load(self) -> None:
        """Anahtarları veritabanından okuyup açar. Hiç etkin anahtar yoksa ilkini oluşturur."""
        async with self._engine.begin() as connection:
            active_id = await read_active_key_id(connection)
            if active_id is None:
                # Servisin iki kopyası aynı anda açılırsa tek etkin anahtar kuralı ikincisini
                # durdurur. İkinci kopya kendi anahtarını bırakır ve birincinin yazdığını okur.
                await _add_active(connection, self._master_key)
                active_id = await read_active_key_id(connection)
            # Transaction içinde: biri açılmazsa az önce eklenen anahtar da geri alınır.
            keys = await _unwrap_all(connection, self._master_key)
        self._keys = keys
        self._active_id = active_id

    def encrypt(self, purpose: Purpose, row_id: uuid.UUID, plaintext: bytes) -> EncryptedValue:
        if self._active_id is None:
            raise RuntimeError("Veri anahtarları yüklenmedi, önce load() çağrılmalı")
        sealed = seal(self._keys[self._active_id], plaintext, _context(purpose, row_id))
        return EncryptedValue(self._active_id, sealed)

    async def decrypt(self, purpose: Purpose, row_id: uuid.UUID, value: EncryptedValue) -> bytes:
        if value.key_id not in self._keys:
            # Anahtar bu süreç açıldıktan sonra eklenmiş olabilir (anahtar değiştirme).
            await self.load()
        key = self._keys.get(value.key_id)
        if key is None:
            raise DecryptionError(f"{value.key_id} veri anahtarı yok")
        try:
            return unseal(key, value.ciphertext, _context(purpose, row_id))
        except OpenError as error:
            raise DecryptionError(f"{purpose} açılamadı, satır {row_id}") from error


def _context(purpose: Purpose, row_id: uuid.UUID) -> str:
    return f"{purpose}:{row_id}"


async def rotate_data_key(engine: AsyncEngine, master_key: MasterKey) -> str:
    """Etkin anahtarı emekliye ayırır, yenisini ekler ve kimliğini döner.

    Emekli anahtar silinmez, eski mesajlar onunla açılır. Çalışan kopyalar yeniden başlayana
    kadar eski anahtarla şifrelemeye devam eder.
    """
    async with engine.begin() as connection:
        await _lock(connection)
        # Ana anahtar yanlışsa burada durur. Yoksa yeni anahtar yanlış ana anahtarla kilitlenirdi.
        await _unwrap_all(connection, master_key)
        await connection.execute(
            update(data_keys)
            .where(data_keys.c.status == "active")
            .values(status="retired", retired_at=func.now())
        )
        return await _add_active(connection, master_key)


async def rewrap_data_keys(engine: AsyncEngine, master_key: MasterKey) -> int:
    """Bütün veri anahtarlarını geçerli ana anahtarla kilitler, kaçının değiştiğini döner.

    Veri anahtarlarının kendisi değişmez, bu yüzden mesajlara dokunulmaz.
    """
    changed = 0
    async with engine.begin() as connection:
        await _lock(connection)
        rows = await connection.execute(select(data_keys.c.id, data_keys.c.master_key_id))
        old = {row.id: row.master_key_id for row in rows}
        for key_id, key in (await _unwrap_all(connection, master_key)).items():
            wrapped = await master_key.wrap(key_id, key)
            if wrapped.master_key_id == old[key_id]:
                continue
            await connection.execute(
                update(data_keys)
                .where(data_keys.c.id == key_id)
                .values(wrapped_key=wrapped.ciphertext, master_key_id=wrapped.master_key_id)
            )
            changed += 1
    return changed


async def _lock(connection: AsyncConnection) -> None:
    # Anahtarları aynı anda iki komut değiştiremez. Mesaj yazmayı ve okumayı durdurmaz.
    await connection.execute(text("LOCK TABLE tbl_data_keys IN SHARE ROW EXCLUSIVE MODE"))


async def read_active_key_id(connection: AsyncConnection) -> str | None:
    query = select(data_keys.c.id).where(data_keys.c.status == "active")
    return (await connection.execute(query)).scalar_one_or_none()


async def _unwrap_all(connection: AsyncConnection, master_key: MasterKey) -> dict[str, bytes]:
    rows = (await connection.execute(select(data_keys))).all()
    return {
        row.id: await master_key.unwrap(row.id, WrappedKey(row.master_key_id, row.wrapped_key))
        for row in rows
    }


async def _add_active(connection: AsyncConnection, master_key: MasterKey) -> str:
    key_id = f"dk-{uuid.uuid4()}"
    wrapped = await master_key.wrap(key_id, new_key())
    await connection.execute(
        insert(data_keys)
        .values(
            id=key_id,
            wrapped_key=wrapped.ciphertext,
            master_key_id=wrapped.master_key_id,
            status="active",
        )
        .on_conflict_do_nothing(
            index_elements=[data_keys.c.status], index_where=text("status = 'active'")
        )
    )
    return key_id
