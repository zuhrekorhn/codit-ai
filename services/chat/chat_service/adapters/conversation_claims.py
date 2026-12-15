"""Misafir sohbetinin hesaba bağlanması PostgreSQL'de (ports/conversation_claims.py)."""

import uuid

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from chat_service.adapters.owned import owned_by, visible_to
from chat_service.adapters.tables import conversations
from chat_service.domain.owner import Guest, Member


class SqlConversationClaims:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def claim(self, guest: Guest, member: Member) -> list[uuid.UUID]:
        mine = (
            select(conversations.c.id)
            .where(conversations.c.trial_session_id == guest.trial_session_id, *visible_to(member))
            .order_by(conversations.c.updated_at.desc(), conversations.c.id.desc())
        )
        async with AsyncSession(self._engine) as session, session.begin():
            await claim_conversations(session, guest, member)
            return list((await session.execute(mine)).scalars())


async def claim_conversations(session: AsyncSession, guest: Guest, member: Member) -> None:
    """user.registered olayını işleyen transaction da bunu kullanır. Başka bir hesaba bağlanmış
    sohbete dokunmaz."""
    await session.execute(
        update(conversations)
        .where(*owned_by(guest))
        .values(workspace_id=member.workspace_id, created_by=member.user_id)
    )
