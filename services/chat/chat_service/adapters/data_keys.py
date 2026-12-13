"""Veri anahtarlarıyla şifreleme (ports/content_cipher.py arayüzünün gerçek hali).

Veri anahtarları tbl_data_keys tablosunda ana anahtarla kilitli durur. Servis açılırken hepsi
açılır ve yalnızca bellekte tutulur. Biri bile açılmazsa servis açılmaz.
"""

import uuid

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from chat_service.adapters.aes_gcm import OpenError, new_key, seal, unseal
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

    async def load(self) -> None:
        """Anahtarları veritabanından okuyup açar. Hiç etkin anahtar yoksa ilkini oluşturur."""
        async with self._engine.begin() as connection:
            rows = (await connection.execute(select(data_keys))).all()
            if not any(row.status == "active" for row in rows):
                await self._add_first(connection)
                rows = (await connection.execute(select(data_keys))).all()
            # Transaction içinde: biri açılmazsa az önce eklenen anahtar da geri alınır.
            keys = {
                row.id: await self._master_key.unwrap(
                    row.id, WrappedKey(row.master_key_id, row.wrapped_key)
                )
                for row in rows
            }
        self._keys = keys
        self._active_id = next(row.id for row in rows if row.status == "active")

    async def _add_first(self, connection: AsyncConnection) -> None:
        key_id = f"dk-{uuid.uuid4()}"
        wrapped = await self._master_key.wrap(key_id, new_key())
        # Servisin iki kopyası aynı anda açılırsa tek etkin anahtar kuralı ikincisini durdurur.
        # İkinci kopya kendi anahtarını bırakır ve birincinin yazdığını okur.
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
