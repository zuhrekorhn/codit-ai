"""Modele gidecek sohbet geçmişi (services/chat/SCHEMA.md, tbl_messages kuralları)."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from chat_service.domain.content import Content, TextPart, is_blank

Role = Literal["user", "assistant"]
MessageStatus = Literal["pending", "streaming", "completed", "failed", "cancelled"]


@dataclass(frozen=True)
class Answer:
    """Bir sıradaki cevabın bir sürümü."""

    variant: int
    status: MessageStatus
    content: Content


@dataclass(frozen=True)
class Turn:
    """Sohbetin bir sırası: kullanıcı mesajı ve ona verilen cevabın sürümleri."""

    question: Content
    answers: tuple[Answer, ...]


@dataclass(frozen=True)
class HistoryMessage:
    role: Role
    content: Content


def is_successful(status: MessageStatus, content: Content) -> bool:
    """Durdurulan cevap da başarılı sayılır, yeter ki metni olsun."""
    return status in ("completed", "cancelled") and not is_blank(content)


def current_answer(answers: Sequence[Answer]) -> Answer | None:
    """Sıranın güncel cevabı: en büyük başarılı sürüm."""
    successful = (answer for answer in answers if is_successful(answer.status, answer.content))
    return max(successful, key=lambda answer: answer.variant, default=None)


def build_history(previous: Sequence[Turn], question: Content) -> list[HistoryMessage]:
    """Önceki sıralar ve cevaplanacak soru, eskiden yeniye.

    Bazı sağlayıcılar iki kullanıcı mesajının art arda gelmesini kabul etmez. Bu yüzden cevapsız
    kalan soru, sonraki soruyla tek mesajda birleşir. Model iki soruyu da görür.
    """
    history: list[HistoryMessage] = []
    waiting: Content = ()
    for turn in previous:
        waiting = _join(waiting, turn.question)
        answer = current_answer(turn.answers)
        if answer is not None:
            history.append(HistoryMessage("user", waiting))
            history.append(HistoryMessage("assistant", answer.content))
            waiting = ()
    history.append(HistoryMessage("user", _join(waiting, question)))
    return history


def _join(waiting: Content, question: Content) -> Content:
    """Cevapsız sorunun ardına sonraki soruyu ekler.

    model bir mesajın parçalarını bitişik birleştirir. Araya boş satır konmazsa iki soru
    tek kelime gibi okunurdu.
    """
    if not waiting:
        return question
    first, *rest = question
    return (*waiting, TextPart("\n\n" + first.text), *rest)
