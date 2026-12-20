"""Temizlik görevi: süresi dolan kayıtları düzenli olarak siler.

Servisin worker süreci run_cleanup'ı çalıştırır ve ona adımlarını verir. Her adım bir grup
satır siler ve kaç satır sildiğini döner. Silinecek satır kalmayana kadar yeniden çağrılır.
Gruplar küçüktür, her biri kendi transaction'ında silinir. Tablo uzun süre kilitli kalmaz.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime, timedelta

from sqlalchemy import Column, Table, delete, func, select, tuple_
from sqlalchemy.ext.asyncio import AsyncEngine

from codit_platform.worker import run_every

logger = logging.getLogger(__name__)

INTERVAL_SECONDS = 60 * 60.0
# Cevap vermeyen bir veritabanı görevi sonsuza kadar bekletmesin.
BATCH_TIMEOUT_SECONDS = 30.0
BATCH_SIZE = 500

# Gönderilmiş olay yalnızca sorun ararken işe yarar. İçinde kullanıcının kimliği olduğu için
# kısa tutulur.
SENT_EVENTS_KEPT_FOR = timedelta(days=7)
# Kaydı silinen bir olay yeniden gelirse ikinci kez işlenir. Süre, ölü mektup kuyruğunda
# bekleyip elle geri konan olaylar da tanınsın diye uzundur (contracts/events/README.md).
PROCESSED_EVENTS_KEPT_FOR = timedelta(days=90)

# Bir grup satır siler, kaç satır sildiğini döner. Silinecek satır yoksa 0.
DeleteBatch = Callable[[], Awaitable[int]]


def delete_old_rows(
    engine: AsyncEngine,
    table: Table,
    written_at: Column[datetime],
    older_than: timedelta,
    *,
    batch_size: int = BATCH_SIZE,
) -> DeleteBatch:
    """written_at zamanı older_than'dan eski satırları silen adım. Zamanı boş satıra dokunmaz."""
    key = tuple(table.primary_key.columns)
    # Zamanları veritabanı yazar, süre de onun saatiyle ölçülür.
    old = select(*key).where(written_at < func.now() - older_than).limit(batch_size)

    async def delete_batch() -> int:
        async with engine.begin() as connection:
            return (await connection.execute(delete(table).where(tuple_(*key).in_(old)))).rowcount

    return delete_batch


def sent_events(engine: AsyncEngine, outbox: Table) -> DeleteBatch:
    """Gönderilmiş olayları siler. Gönderilmemiş olayın published_at değeri boştur, o kalır."""
    return delete_old_rows(engine, outbox, outbox.c.published_at, SENT_EVENTS_KEPT_FOR)


def processed_events(engine: AsyncEngine, table: Table) -> DeleteBatch:
    return delete_old_rows(engine, table, table.c.processed_at, PROCESSED_EVENTS_KEPT_FOR)


async def clean_up(steps: Mapping[str, DeleteBatch], stop: asyncio.Event) -> bool:
    """Adımları sırayla bitirir. Bir adımın hatası diğerlerini durdurmaz, sonuç False olur."""
    succeeded = True
    for step, delete_batch in steps.items():
        count = 0
        try:
            while not stop.is_set():
                async with asyncio.timeout(BATCH_TIMEOUT_SECONDS):
                    deleted = await delete_batch()
                if not deleted:
                    break
                count += deleted
        except Exception as error:
            # Geçici bir hata olabilir, sonraki turda yeniden denenir.
            succeeded = False
            logger.error("cleanup.failed", extra={"step": step, "error": type(error).__name__})
        if count:
            logger.info("cleanup.deleted", extra={"step": step, "count": count})
    return succeeded


async def run_cleanup(steps: Mapping[str, DeleteBatch], stop: asyncio.Event) -> None:
    """stop işaretlenene kadar saatte bir temizlik yapar. İlki worker açılınca başlar."""
    await run_every(INTERVAL_SECONDS, lambda: clean_up(steps, stop), stop, name="cleanup")
