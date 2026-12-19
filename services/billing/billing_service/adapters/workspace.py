"""Çalışma alanının kilidi ve kapalı olup olmadığı. Krediyi değiştiren her akış bunu kullanır."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime

from codit_platform.http_client import ServiceUnavailableError
from psycopg.errors import LockNotAvailable
from sqlalchemy import exists, func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from billing_service.adapters.tables import deleted_accounts

# chat bir istekten 5 saniyede vazgeçer. Kilit bundan önce bırakılmalı, yoksa vazgeçilen istekler
# beklemeyi sürdürür ve tek bir alan havuzdaki bütün bağlantıları doldurabilir.
LOCK_TIMEOUT = "3s"


@asynccontextmanager
async def short_transaction(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    """Kilidi en fazla LOCK_TIMEOUT kadar bekleyen transaction. Aşılırsa istek 503 alır."""
    try:
        async with engine.begin() as connection:
            await connection.execute(text(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'"))
            yield connection
    except OperationalError as error:
        if isinstance(error.orig, LockNotAvailable):
            raise ServiceUnavailableError("workspace lock") from None
        raise


async def lock_workspace(connection: AsyncConnection, workspace_id: uuid.UUID) -> datetime:
    """Alanın kilidini alır ve kilidin alındığı anı döner.

    Transaction'ın ilk adımı olmalıdır. Kredi bundan sonra okunur, yoksa kilit beklenirken
    değişmiş olabilir. Süre kontrolü ve yazılan satırların zamanı dönen anı kullanır, çünkü
    now() beklemeden önceki andır. Kilit, transaction bitince kendiliğinden kalkar.
    """
    key = func.hashtextextended(str(workspace_id), 0)
    await connection.execute(select(func.pg_advisory_xact_lock(key)))
    locked_at: datetime = (await connection.execute(select(func.clock_timestamp()))).scalar_one()
    return locked_at


async def is_closed(connection: AsyncConnection, workspace_id: uuid.UUID) -> bool:
    found = exists().where(deleted_accounts.c.workspace_id == workspace_id)
    return bool(await connection.scalar(select(found)))
