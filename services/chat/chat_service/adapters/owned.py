"""Bir sahibin görebildiği sohbetler. Sohbete dokunan bütün sorgular bu koşulu kullanır."""

from sqlalchemy import ColumnElement

from chat_service.adapters.tables import conversations
from chat_service.domain.owner import Guest, Owner


def owned_by(owner: Owner) -> tuple[ColumnElement[bool], ...]:
    """Silinmiş sohbetleri de kapsar."""
    if isinstance(owner, Guest):
        # Hesaba bağlanmış sohbet trial_session_id'yi taşımayı sürdürür, ama artık üyenindir.
        return (
            conversations.c.trial_session_id == owner.trial_session_id,
            conversations.c.workspace_id.is_(None),
        )
    return (conversations.c.workspace_id == owner.workspace_id,)


def visible_to(owner: Owner) -> tuple[ColumnElement[bool], ...]:
    return *owned_by(owner), conversations.c.deleted_at.is_(None)
