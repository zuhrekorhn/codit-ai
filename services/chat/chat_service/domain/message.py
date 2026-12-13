"""Kayıtlı mesajın arayüze gösterilen hali ve bir sıranın hangi sürümünün gösterileceği."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from chat_service.domain.completion import FailureCode, FinishReason
from chat_service.domain.content import Content
from chat_service.domain.history import MessageStatus, Role, is_successful

OPEN_STATUSES: tuple[MessageStatus, ...] = ("pending", "streaming")


@dataclass(frozen=True)
class StoredMessage:
    id: uuid.UUID
    conversation_id: uuid.UUID
    seq: int
    variant: int
    role: Role
    status: MessageStatus
    finish_reason: FinishReason | None
    error_code: FailureCode | None
    model_id: uuid.UUID | None
    content: Content
    created_at: datetime
    completed_at: datetime | None
    # Bu sıradaki cevap sürümlerinin sayısı.
    variant_count: int = 1

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_STATUSES


def shown_answer(answers: Sequence[StoredMessage]) -> StoredMessage | None:
    """Akan sürüm varsa o, yoksa en büyük başarılı sürüm, o da yoksa en büyük sürüm."""

    def rank(answer: StoredMessage) -> tuple[bool, bool, int]:
        return answer.is_open, is_successful(answer.status, answer.content), answer.variant

    return max(answers, key=rank, default=None)
