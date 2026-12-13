"""Cevap üretirken modele giden ve modelden gelen parçalar."""

from dataclasses import dataclass
from typing import Literal

from model_service.domain.usage import TokenUsage

Role = Literal["user", "assistant"]
FinishReason = Literal["stop", "length", "content_filter"]


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    text: str


@dataclass(frozen=True)
class TextChunk:
    """Cevabın yeni gelen metin parçası."""

    text: str


@dataclass(frozen=True)
class Finished:
    """Cevap tamamlandı. usage yalnızca token sayıları gelmediyse None olur."""

    reason: FinishReason
    usage: TokenUsage | None


class ProviderError(Exception):
    """Model cevap veremedi ya da cevap yarıda kesildi.

    reason log içindir: durum kodu ya da hatanın türü. Sağlayıcının hata metni buraya yazılmaz,
    çünkü içinde kullanıcının mesajı geçebilir.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason
