"""Çalışma alanının kilidi ve kapalı olup olmadığı. Krediyi değiştiren her akış bunu kullanır."""

import uuid
from datetime import datetime

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncConnection

from billing_service.adapters.tables import deleted_accounts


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
