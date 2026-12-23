"""Modele giden sohbet mesajı ve tahmindeki token sayısı."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

from model_service.domain.pricing import SYSTEM_PROMPT_TOKENS, estimate_message_tokens

Role = Literal["user", "assistant"]
ImageType = Literal["image/png", "image/jpeg", "image/webp"]

# Tahminde bir görselin token'ı. OpenAI bir görseli bundan fazla saymıyor (ADR 0021). Ölçüye göre
# hesaplanmaz: yanlış okunan bir ölçü rezervi eksik bırakırdı.
IMAGE_TOKENS = 3_000


@dataclass(frozen=True)
class InputImage:
    """Kullanıcının mesajına eklediği görsel."""

    width: int
    height: int
    content_type: ImageType
    # base64. Tahminde ve chat görseli okuyamadıysa None. Log'a yazılmasın diye repr'de yok.
    data: str | None = field(default=None, repr=False)


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    text: str
    images: tuple[InputImage, ...] = ()

    @property
    def tokens(self) -> int:
        """Tahmini token sayısı, bilerek yüksek. İçeriği gelmeyen görsel de tam sayılır.

        Sayılmasaydı tahminde çıkarılan mesajlar cevapta geri gelebilir ve rezerv yetmezdi.
        """
        return estimate_message_tokens(self.text) + IMAGE_TOKENS * len(self.images)


def estimate_history_tokens(messages: Iterable[ChatMessage]) -> int:
    """Mesajların ve sistem promptunun tahmini token sayısı."""
    return SYSTEM_PROMPT_TOKENS + sum(message.tokens for message in messages)
