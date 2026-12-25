"""Giden kutusunda bekleyen hata olayları (ports/late_spendings.py'nin gerçek hali).

Ayrı bir tablo yok. Gönderilme zamanı gelmemiş ve hiç denenmemiş message.failed bekliyor demektir.
"""

import dataclasses
import uuid

from sqlalchemy import cast, func, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from chat_service.adapters.key_costs import key_costs_field
from chat_service.adapters.tables import outbox
from chat_service.domain.completion import AnswerSpending
from chat_service.ports.late_spendings import WaitingSpending

# Bir turda sorulacak en çok olay.
BATCH = 100
_WAITING = (
    outbox.c.event_type == "message.failed",
    outbox.c.published_at.is_(None),
    # Denenmiş olay RabbitMQ'ya ulaşmış olabilir, içeriği artık değiştirilemez.
    outbox.c.attempts == 0,
    outbox.c.next_attempt_at > func.now(),
)


class SqlLateSpendings:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def find_waiting(self) -> list[WaitingSpending]:
        query = (
            select(
                outbox.c.id,
                outbox.c.payload["message_id"].astext.label("answer_id"),
                (func.now() - outbox.c.created_at).label("age"),
            )
            .where(*_WAITING)
            .order_by(outbox.c.next_attempt_at)
            .limit(BATCH)
        )
        async with AsyncSession(self._engine) as session:
            rows = (await session.execute(query)).all()
        return [WaitingSpending(row.id, uuid.UUID(row.answer_id), row.age) for row in rows]

    async def release(self, event_id: uuid.UUID, spending: AnswerSpending | None) -> bool:
        """Koşullar yazarken yeniden denetlenir. Relay ya da başka bir worker önce davranmış
        olabilir."""
        query = (
            update(outbox)
            .where(outbox.c.id == event_id, *_WAITING)
            .values(
                payload=outbox.c.payload.concat(cast(_fields(spending), JSONB)),
                next_attempt_at=func.now(),
            )
            .returning(outbox.c.id)
        )
        async with AsyncSession(self._engine) as session, session.begin():
            return (await session.execute(query)).one_or_none() is not None


def _fields(spending: AnswerSpending | None) -> dict[str, object]:
    """Olayın değişecek alanları. Harcamanın alanları olaydakilerle aynı adı taşır."""
    if spending is None:
        return {}
    fields = dataclasses.asdict(spending)
    del fields["running"], fields["key_costs"]
    fallback = spending.fallback_from_model_id
    return (
        fields
        | key_costs_field(spending.key_costs)
        | {
            "model_id": str(spending.model_id),
            "fallback_from_model_id": None if fallback is None else str(fallback),
        }
    )
