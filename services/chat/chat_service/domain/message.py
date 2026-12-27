"""Kayıtlı mesajın arayüze gösterilen hali ve bir sıranın hangi sürümünün gösterileceği."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from chat_service.domain.completion import FailureCode, FinishReason
from chat_service.domain.content import Content, WebSearch
from chat_service.domain.history import MessageStatus, Role, is_successful
from chat_service.domain.image import ImageOptions

OPEN_STATUSES: tuple[MessageStatus, ...] = ("pending", "streaming")
Rating = Literal["like", "dislike"]


class CannotRateError(Exception):
    """Mesaj beğenilemez: soru, bitmemiş cevap ya da metni olmayan cevap."""


class CannotCancelError(Exception):
    """Bekleyen görsel durdurulamaz, sağlayıcıya giden istek geri alınamıyor (ADR 0011)."""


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
    # Kullanıcının bu cevap için seçimi. None: seçim yok.
    rating: Rating | None = None
    # Kullanıcı bu cevabı şikâyet etti.
    is_reported: bool = False
    # Görsel sırasının ayarları, sorunun ve cevabın ikisinde de. None: metin sırası.
    image: ImageOptions | None = None
    # Tamamlanan görselin dosyaları, sırasıyla.
    file_ids: tuple[uuid.UUID, ...] = ()
    # Önceki görselin dosyasını gösteren cevap. Yeni görsel üretilmedi, kredi harcanmadı.
    is_resized: bool = False
    # Cevap için internette arandıysa kaynakları. Modele geri gönderilmez.
    web_search: WebSearch | None = None

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_STATUSES

    @property
    def is_successful(self) -> bool:
        return is_successful(self.status, self.content, is_image=self.image is not None)

    @property
    def can_be_rated(self) -> bool:
        """Beğenilebilir ve şikâyet edilebilir."""
        return self.role == "assistant" and self.is_successful


def shown_answer(answers: Sequence[StoredMessage]) -> StoredMessage | None:
    """Akan sürüm varsa o, yoksa en büyük başarılı sürüm, o da yoksa en büyük sürüm."""

    def rank(answer: StoredMessage) -> tuple[bool, bool, int]:
        return answer.is_open, answer.is_successful, answer.variant

    return max(answers, key=rank, default=None)
