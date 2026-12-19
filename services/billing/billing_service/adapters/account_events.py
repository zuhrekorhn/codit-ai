"""account'un user.deleted olayını işler.

Sözleşme: contracts/events/user.deleted.v1.json.
"""

import uuid

from codit_platform.consumer import Event
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from billing_service.adapters.deleted_accounts import SqlDeletedAccounts
from billing_service.adapters.payload import parse_payload
from billing_service.application.delete_account import DeleteAccount
from billing_service.domain.deleted_account import DeletedAccount


class _UserDeleted(BaseModel):
    user_id: uuid.UUID
    workspace_ids: tuple[uuid.UUID, ...]


async def delete_account(session: AsyncSession, event: Event) -> None:
    payload = parse_payload(_UserDeleted, event)
    account = DeletedAccount(payload.user_id, payload.workspace_ids)
    await DeleteAccount(SqlDeletedAccounts(session))(account)
