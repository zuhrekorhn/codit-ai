"""account'un user.deleted olayını silinmiş hesaba çevirir.

Sözleşme: contracts/events/user.deleted.v1.json.
"""

import logging
import uuid

from codit_platform.consumer import Event, PermanentEventError
from pydantic import BaseModel, ValidationError

from chat_service.domain.deleted_account import DeletedAccount

logger = logging.getLogger(__name__)


class _UserDeleted(BaseModel):
    user_id: uuid.UUID
    workspace_ids: tuple[uuid.UUID, ...]


def to_deleted_account(event: Event) -> DeletedAccount:
    """Sözleşmeye uymayan içerik tekrar denenince düzelmez, olay DLQ'ya gider."""
    try:
        payload = _UserDeleted.model_validate(event.payload)
    except ValidationError as error:
        # Yalnızca alan adları yazılır, değerleri değil.
        fields = [".".join(str(part) for part in item["loc"]) for item in error.errors()]
        logger.error(
            "chat.invalid_payload", extra={"event_id": str(event.event_id), "fields": fields}
        )
        raise PermanentEventError("payload does not match the contract") from None
    return DeletedAccount(payload.user_id, payload.workspace_ids)
