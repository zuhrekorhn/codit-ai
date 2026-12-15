"""account'un olaylarını chat'in anladığı nesnelere çevirir.

Sözleşmeler: contracts/events/user.deleted.v1.json ve user.registered.v1.json.
"""

import logging
import uuid

from codit_platform.consumer import Event, PermanentEventError
from pydantic import BaseModel, ValidationError

from chat_service.domain.deleted_account import DeletedAccount
from chat_service.domain.owner import Guest, Member

logger = logging.getLogger(__name__)


class _UserDeleted(BaseModel):
    user_id: uuid.UUID
    workspace_ids: tuple[uuid.UUID, ...]


class _UserRegistered(BaseModel):
    user_id: uuid.UUID
    workspace_id: uuid.UUID
    trial_session_id: uuid.UUID | None


def to_deleted_account(event: Event) -> DeletedAccount:
    payload = _read(_UserDeleted, event)
    return DeletedAccount(payload.user_id, payload.workspace_ids)


def to_claim(event: Event) -> tuple[Guest, Member] | None:
    """Üye olan misafir ve yeni hesabı. Kişi misafirken hiç yazmadıysa None döner."""
    payload = _read(_UserRegistered, event)
    if payload.trial_session_id is None:
        return None
    return Guest(payload.trial_session_id), Member(payload.workspace_id, payload.user_id)


def _read[T: BaseModel](model: type[T], event: Event) -> T:
    """Sözleşmeye uymayan içerik tekrar denenince düzelmez, olay DLQ'ya gider."""
    try:
        return model.model_validate(event.payload)
    except ValidationError as error:
        # Yalnızca alan adları yazılır, değerleri değil.
        fields = [".".join(str(part) for part in item["loc"]) for item in error.errors()]
        logger.error(
            "chat.invalid_payload", extra={"event_id": str(event.event_id), "fields": fields}
        )
        raise PermanentEventError("payload does not match the contract") from None
