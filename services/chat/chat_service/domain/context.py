"""Sohbetin doluluğu ve özetin durumu: arayüzdeki halka bunu gösterir (ADR 0020).

Mesajların şifresi açılmadan, yalnızca saklanan boylarından hesaplanır. Şifreleme her metne birkaç
bayt eklediği için halka gerçek sınırdan çok az önce dolar.
"""

from dataclasses import dataclass
from typing import Literal

from chat_service.domain import summary
from chat_service.domain.history import MAX_SENT_IMAGES


@dataclass(frozen=True)
class TurnSize:
    """Bir sıranın sorusunun ve güncel cevabının boyu, bayt."""

    question: int
    answer: int
    # Soruya eklenen görsel sayısı.
    images: int = 0


@dataclass(frozen=True)
class SectionSize:
    to_seq: int
    size: int
    is_active: bool


@dataclass(frozen=True)
class StoredContext:
    turns: tuple[TurnSize, ...]
    sections: tuple[SectionSize, ...]
    # Bir kopya şu an özetliyor.
    is_running: bool
    # Kullanıcı "Topla" dedi, özet çıkınca hemen kullanılacak.
    is_requested: bool


@dataclass(frozen=True)
class ContextView:
    fullness_percent: int
    state: Literal["idle", "summarizing"]
    can_summarize: bool
    summarized_until_seq: int | None


def view_context(stored: StoredContext) -> ContextView:
    active = [section for section in stored.sections if section.is_active]
    until = active[-1].to_seq if active else 0
    size = _size(stored, active, until)
    # Sessiz hazırlık kullanıcıya gösterilmez.
    is_visible = stored.is_running and (stored.is_requested or size >= summary.USE_AT_BYTES)
    return ContextView(
        fullness_percent=min(100, size * 100 // summary.USE_AT_BYTES),
        state="summarizing" if is_visible else "idle",
        can_summarize=not is_visible and _can_summarize(stored, active),
        summarized_until_seq=until or None,
    )


def _size(stored: StoredContext, active: list[SectionSize], until: int) -> int:
    long_texts = sum(
        turn.question for turn in stored.turns[:until] if turn.question > summary.LONG_TEXT_BYTES
    )
    return (
        min(sum(section.size for section in active), summary.SUMMARY_BYTES)
        + min(long_texts, summary.VERBATIM_BYTES)
        + sum(turn.question + turn.answer for turn in stored.turns[until:])
        + min(sum(turn.images for turn in stored.turns[until:]), MAX_SENT_IMAGES)
        * summary.IMAGE_BYTES
    )


def _can_summarize(stored: StoredContext, active: list[SectionSize]) -> bool:
    if len(active) < len(stored.sections):
        return True
    sizes = [
        turn.question + turn.answer + turn.images * summary.IMAGE_BYTES for turn in stored.turns
    ]
    return bool(summary.section_ranges(sizes, active[-1].to_seq if active else 0))
