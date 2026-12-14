"""account'un user.deleted olayını silinmiş hesaba çevirir.

Sözleşme: contracts/events/user.deleted.v1.json.
"""

import uuid

from codit_platform.consumer import Event
from pydantic import BaseModel

from usage_service.adapters.payload import parse_payload
from usage_service.domain.deleted_account import DeletedAccount


class _UserDeleted(BaseModel):
    user_id: uuid.UUID
    workspace_ids: tuple[uuid.UUID, ...]


def to_deleted_account(event: Event) -> DeletedAccount:
    payload = parse_payload(_UserDeleted, event)
    return DeletedAccount(payload.user_id, payload.workspace_ids)
