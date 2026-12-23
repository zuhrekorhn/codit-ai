"""Modele gidecek sohbet geçmişi (services/chat/SCHEMA.md, tbl_messages kuralları)."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from chat_service.domain.content import Content, TextPart, is_blank
from chat_service.domain.image import ImageOptions
from chat_service.domain.route import NO_GUESS, TaskGuess

Role = Literal["user", "assistant"]
MessageStatus = Literal["pending", "streaming", "completed", "failed", "cancelled"]

# Metin modeli görseli göremez. Not, görselin içeriğini uydurmasın diye bunu da söyler.
IMAGE_NOTE = "[Bu isteğe bir görsel oluşturuldu ve kullanıcıya gösterildi. Görseli göremezsin.]"


@dataclass(frozen=True)
class Answer:
    """Bir sıradaki cevabın bir sürümü."""

    variant: int
    status: MessageStatus
    content: Content
    # Görselin sonucu media-jobs'taki dosyadır. content, yazıyla istenen görselde çizilen tariftir,
    # "+" menüsünden istenen görselde boştur.
    is_image: bool = False
    # Sorunun görev türü. Yeniden üretilen cevap bunu devralır.
    task: TaskGuess = NO_GUESS


@dataclass(frozen=True)
class Turn:
    """Sohbetin bir sırası: kullanıcı mesajı ve ona verilen cevabın sürümleri."""

    question: Content
    answers: tuple[Answer, ...]
    # Görsel isteğinin ayarları. None: metin sırası.
    image: ImageOptions | None = None


@dataclass(frozen=True)
class HistoryMessage:
    role: Role
    content: Content


def is_successful(status: MessageStatus, content: Content, *, is_image: bool = False) -> bool:
    """Durdurulan cevap da başarılı sayılır, yeter ki metni olsun. Görsel tamamlanınca başarılı."""
    if is_image:
        return status == "completed"
    return status in ("completed", "cancelled") and not is_blank(content)


def current_answer(answers: Sequence[Answer]) -> Answer | None:
    """Sıranın güncel cevabı: en büyük başarılı sürüm."""
    successful = (
        answer
        for answer in answers
        if is_successful(answer.status, answer.content, is_image=answer.is_image)
    )
    return max(successful, key=lambda answer: answer.variant, default=None)


def build_history(previous: Sequence[Turn], question: Content) -> list[HistoryMessage]:
    """Önceki sıralar ve cevaplanacak soru, eskiden yeniye.

    Bazı sağlayıcılar iki kullanıcı mesajının art arda gelmesini kabul etmez. Bu yüzden cevapsız
    kalan soru, sonraki soruyla tek mesajda birleşir. Model iki soruyu da görür.

    Görsel sırası kendi başınadır. Tamamlanan görsel kısa bir notla ve varsa tarifiyle girer.
    Oluşturulamayan görselin isteği hiç girmez, çünkü sonraki soruyla ilgisi yoktur.
    """
    history, waiting = _answered(previous)
    history.append(HistoryMessage("user", _join(waiting, question)))
    return history


def past_messages(turns: Sequence[Turn]) -> list[HistoryMessage]:
    """Sıraların mesajları, sonunda yeni soru olmadan. Son soru cevapsızsa o da vardır."""
    history, waiting = _answered(turns)
    return [*history, HistoryMessage("user", waiting)] if waiting else history


def _answered(turns: Sequence[Turn]) -> tuple[list[HistoryMessage], Content]:
    """Cevabı olan sorular cevaplarıyla ve sonda cevapsız kalan soru."""
    history: list[HistoryMessage] = []
    waiting: Content = ()
    for turn in turns:
        answer = current_answer(turn.answers)
        if turn.image is not None and answer is None:
            continue
        waiting = _join(waiting, turn.question)
        if answer is not None:
            reply = _image_reply(answer) if answer.is_image else answer.content
            history.append(HistoryMessage("user", waiting))
            history.append(HistoryMessage("assistant", reply))
            waiting = ()
    return history, waiting


def _image_reply(answer: Answer) -> Content:
    drawing = "".join(part.text for part in answer.content)
    if not drawing:
        return (TextPart(IMAGE_NOTE),)
    return (TextPart(f"{IMAGE_NOTE}\n[Görselin tarifi: {drawing}]"),)


def _join(waiting: Content, question: Content) -> Content:
    """Cevapsız sorunun ardına sonraki soruyu ekler.

    model bir mesajın parçalarını bitişik birleştirir. Araya boş satır konmazsa iki soru
    tek kelime gibi okunurdu.
    """
    if not waiting:
        return question
    first, *rest = question
    return (*waiting, TextPart("\n\n" + first.text), *rest)
