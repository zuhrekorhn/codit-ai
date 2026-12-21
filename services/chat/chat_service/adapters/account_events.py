"""account'un olaylarını chat'in anladığı nesnelere çevirir.

Sözleşmeler: contracts/events/user.deleted.v1.json ve user.registered.v1.json.
"""

import uuid

from codit_platform.consumer import Event
from pydantic import BaseModel

from chat_service.adapters.payload import parse_payload
from chat_service.domain.deleted_account import DeletedAccount
from chat_service.domain.owner import Guest, Member


class _UserDeleted(BaseModel):
    user_id: uuid.UUID
    workspace_ids: tuple[uuid.UUID, ...]


class _UserRegistered(BaseModel):
    user_id: uuid.UUID
    workspace_id: uuid.UUID
    trial_session_id: uuid.UUID | None


def to_deleted_account(event: Event) -> DeletedAccount:
    payload = parse_payload(_UserDeleted, event)
    return DeletedAccount(payload.user_id, payload.workspace_ids)


def to_claim(event: Event) -> tuple[Guest, Member] | None:
    """Üye olan misafir ve yeni hesabı. Kişi misafirken hiç yazmadıysa None döner."""
    payload = parse_payload(_UserRegistered, event)
    if payload.trial_session_id is None:
        return None
    return Guest(payload.trial_session_id), Member(payload.workspace_id, payload.user_id)
