"""Modele giden sohbet mesajı ve tahmindeki token sayısı."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from model_service.domain.pricing import SYSTEM_PROMPT_TOKENS, estimate_message_tokens

Role = Literal["user", "assistant"]


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    text: str

    @property
    def tokens(self) -> int:
        """Tahmini token sayısı, bilerek yüksek."""
        return estimate_message_tokens(self.text)


def estimate_history_tokens(messages: Iterable[ChatMessage]) -> int:
    """Mesajların ve sistem promptunun tahmini token sayısı."""
    return SYSTEM_PROMPT_TOKENS + sum(message.tokens for message in messages)
