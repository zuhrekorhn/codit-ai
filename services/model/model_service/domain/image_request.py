"""Kullanıcının mesajı görsel istiyor mu? Küçük bir modele sorulan soru ve cevabı (ADR 0018).

Aynı istekte mesajın türü de sorulur (domain/task_type.py).
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from model_service.domain.completion import ChatMessage
from model_service.domain.task_type import TASK_TYPES

# "Saçları kısa olsun" gibi bir mesaj öncekiler olmadan anlaşılmaz, ama bütün sohbet de gerekmez.
MAX_MESSAGES = 8
# Uzun metnin başı ve sonu gider, istek genelde orada yazar.
MAX_MESSAGE_CHARACTERS = 2_000
# Görsel modeline gidecek metnin sınırı (contracts/openapi/media-jobs.yaml, StartRequest).
MAX_DRAWING_CHARACTERS = 4_000
# 4.000 karakterlik tarif ve modelin düşünmesi sığar.
MAX_OUTPUT_TOKENS = 2_500

ANSWER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "draw": {"type": "boolean"},
        "prompt": {"type": "string"},
        "task_type": {"type": "string", "enum": list(TASK_TYPES)},
    },
    "required": ["draw", "prompt", "task_type"],
    "additionalProperties": False,
}


class UnreadableAnswerError(Exception):
    """Model istenen biçimde cevap vermedi."""


@dataclass(frozen=True)
class ImageDecision:
    # Çizilecek görselin tarifi. None: mesaj görsel istemiyor.
    drawing: str | None


NO_IMAGE = ImageDecision(None)


def recent_messages(messages: Sequence[ChatMessage]) -> list[ChatMessage]:
    """Sorulacak mesajlar. Geçmiş kırpılınca da kullanıcı mesajıyla başlar."""
    recent = list(messages[-MAX_MESSAGES:])
    if recent[0].role == "assistant":
        del recent[0]
    return [ChatMessage(message.role, _shortened(message.text)) for message in recent]


def _shortened(text: str) -> str:
    if len(text) <= MAX_MESSAGE_CHARACTERS:
        return text
    half = MAX_MESSAGE_CHARACTERS // 2
    return f"{text[:half]}\n…\n{text[-half:]}"


def read_decision(answer: str) -> ImageDecision:
    """Çizilmesi istenen ama tarifi boş gelen cevap da okunamaz sayılır."""
    try:
        fields = json.loads(answer)
        draw, prompt = fields["draw"], fields["prompt"]
    except (ValueError, TypeError, KeyError):
        # Hata cevabın metnini taşır, zincire eklenmez.
        raise UnreadableAnswerError from None
    if draw is False:
        return NO_IMAGE
    if draw is not True or not isinstance(prompt, str) or not prompt.strip():
        raise UnreadableAnswerError
    return ImageDecision(prompt.strip()[:MAX_DRAWING_CHARACTERS])
