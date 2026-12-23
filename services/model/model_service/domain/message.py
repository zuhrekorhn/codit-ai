"""Modele giden sohbet mesajı ve tahmindeki token sayısı."""

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Literal

from model_service.domain.pricing import SYSTEM_PROMPT_TOKENS, estimate_message_tokens

Role = Literal["user", "assistant"]
ImageType = Literal["image/png", "image/jpeg", "image/webp"]

# Tahminde bir görselin token'ı. OpenAI bir görseli bundan fazla saymıyor (ADR 0021). Ölçüye göre
# hesaplanmaz: yanlış okunan bir ölçü rezervi eksik bırakırdı.
IMAGE_TOKENS = 3_000
# OpenAI görseli bu kenarda karelere böler, kare başına 1,2 token ve en çok 2.500 kare sayar.
_TILE_SIDE = 32
_MAX_TILES = 2_500

# Modele görselin yerine giden notlar.
UNSEEN_NOTE = "[Kullanıcı bu mesaja görsel ekledi, sen görselleri göremiyorsun.]"
UNREADABLE_NOTE = "[Kullanıcı bu mesaja görsel ekledi, görsel şu an açılamıyor.]"


@dataclass(frozen=True)
class InputImage:
    """Kullanıcının mesajına eklediği görsel."""

    width: int
    height: int
    # Görsel okunmadıysa tür de bilinmez.
    content_type: ImageType | None
    # base64. Tahminde ve chat görseli okuyamadıysa None. Log'a yazılmasın diye repr'de yok.
    data: str | None = field(default=None, repr=False)

    @property
    def measured_tokens(self) -> int:
        """Modelin saydığı token, ölçüden. Yalnızca sayı gelmeyen cevapta kullanılır."""
        tiles = -(-self.width // _TILE_SIDE) * -(-self.height // _TILE_SIDE)
        return min(tiles, _MAX_TILES) * 6 // 5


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


def readable(messages: Iterable[ChatMessage], *, can_see: bool) -> list[ChatMessage]:
    """Modele gidecek mesajlar. Gösterilemeyen görselin yerine metnin sonuna not eklenir."""
    return [_readable(message, can_see=can_see) for message in messages]


def _readable(message: ChatMessage, *, can_see: bool) -> ChatMessage:
    shown = tuple(image for image in message.images if can_see and image.data is not None)
    if len(shown) == len(message.images):
        return message
    note = UNREADABLE_NOTE if can_see else UNSEEN_NOTE
    return replace(message, text=f"{message.text}\n\n{note}".lstrip(), images=shown)
