"""Modele gidecek sohbet geçmişi (services/chat/SCHEMA.md, tbl_messages kuralları)."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

from chat_service.domain.content import Content, TextPart, is_blank
from chat_service.domain.image import ImageOptions
from chat_service.domain.route import NO_GUESS, TaskGuess

Role = Literal["user", "assistant"]
MessageStatus = Literal["pending", "streaming", "completed", "failed", "cancelled"]

# Metin modeli görseli göremez. Not, görselin içeriğini uydurmasın diye bunu da söyler.
IMAGE_NOTE = "[Bu isteğe bir görsel oluşturuldu ve kullanıcıya gösterildi. Görseli göremezsin.]"

# Kullanıcının eklediği görsel gönderilmeyince yerine bu gider (ADR 0021).
ATTACHED_NOTE = "[Kullanıcı bu mesaja görsel ekledi, görsel bu istekte gönderilmedi.]"
# Bir istekte giden görsel sayısı. Aşılınca en eski görseller beşer beşer nota döner. Tek tek
# dönseydi sağlayıcının önbelleği her yeni görselde bozulurdu.
MAX_SENT_IMAGES = 10
_IMAGE_STEP = 5


@dataclass(frozen=True)
class AttachedImage:
    """Kullanıcının mesajına eklediği görsel. Dosyanın kendisi media-jobs'tadır."""

    file_id: uuid.UUID
    width: int
    height: int


@dataclass(frozen=True)
class DrawnImage:
    """Görsel cevabının kaydı: cevabın, işin ve modelin kimlikleri."""

    answer_id: uuid.UUID
    job_id: uuid.UUID
    model_id: uuid.UUID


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
    # Yalnızca görsel cevabında vardır.
    drawn: DrawnImage | None = None


@dataclass(frozen=True)
class Turn:
    """Sohbetin bir sırası: kullanıcı mesajı ve ona verilen cevabın sürümleri."""

    question: Content
    answers: tuple[Answer, ...]
    # Görsel isteğinin ayarları. None: metin sırası.
    image: ImageOptions | None = None
    # Soruya eklenen görseller.
    attached: tuple[AttachedImage, ...] = ()


@dataclass(frozen=True)
class HistoryMessage:
    role: Role
    content: Content
    attached: tuple[AttachedImage, ...] = ()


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


def build_history(
    previous: Sequence[Turn], question: Content, attached: tuple[AttachedImage, ...] = ()
) -> list[HistoryMessage]:
    """Önceki sıralar ve cevaplanacak soru, eskiden yeniye.

    Bazı sağlayıcılar iki kullanıcı mesajının art arda gelmesini kabul etmez. Bu yüzden cevapsız
    kalan soru, sonraki soruyla tek mesajda birleşir. Model iki soruyu da görür.

    Görsel sırası kendi başınadır. Tamamlanan görsel kısa bir notla ve varsa tarifiyle girer.
    Oluşturulamayan görselin isteği hiç girmez, çünkü sonraki soruyla ilgisi yoktur.

    Cevapsız kalan sorunun ekli görseli nota döner. Modelin reddettiği bir görsel, yoksa sonraki
    bütün soruları da reddettirirdi.
    """
    history, waiting = _answered(previous)
    history.append(HistoryMessage("user", _join(waiting, question), attached))
    return _with_newest_images(history)


def past_messages(turns: Sequence[Turn]) -> list[HistoryMessage]:
    """Sıraların mesajları, sonunda yeni soru olmadan. Son soru cevapsızsa o da vardır."""
    history, waiting = _answered(turns)
    return _with_newest_images([*history, HistoryMessage("user", waiting)] if waiting else history)


def without_images(messages: Sequence[HistoryMessage]) -> list[HistoryMessage]:
    """Görsel kabul etmeyen istekler (yönlendirme, özet) için: her görselin yerinde not vardır."""
    return [_noted(message) for message in messages]


def _answered(turns: Sequence[Turn]) -> tuple[list[HistoryMessage], Content]:
    """Cevabı olan sorular cevaplarıyla ve sonda cevapsız kalan soru."""
    history: list[HistoryMessage] = []
    waiting: Content = ()
    for turn in turns:
        answer = current_answer(turn.answers)
        if turn.image is not None and answer is None:
            continue
        question = HistoryMessage("user", turn.question, turn.attached)
        if answer is None:
            waiting = _join(waiting, _noted(question).content)
            continue
        reply = _image_reply(answer, turn.image) if answer.is_image else answer.content
        history.append(replace(question, content=_join(waiting, turn.question)))
        history.append(HistoryMessage("assistant", reply))
        waiting = ()
    return history, waiting


def _with_newest_images(messages: list[HistoryMessage]) -> list[HistoryMessage]:
    """En yeni görselleri bırakır. Bir mesajın görselleri birlikte kalır ya da birlikte çıkar."""
    extra = sum(len(message.attached) for message in messages) - MAX_SENT_IMAGES
    # Bir üst beşe yuvarlanır.
    leaving = -(-extra // _IMAGE_STEP) * _IMAGE_STEP
    limited = []
    for message in messages:
        if leaving > 0 and message.attached:
            leaving -= len(message.attached)
            message = _noted(message)
        limited.append(message)
    return limited


def _noted(message: HistoryMessage) -> HistoryMessage:
    if not message.attached:
        return message
    note = TextPart(f"\n\n{ATTACHED_NOTE}" if message.content else ATTACHED_NOTE)
    return HistoryMessage(message.role, (*message.content, note))


def _image_reply(answer: Answer, image: ImageOptions | None) -> Content:
    drawing = "".join(part.text for part in answer.content)
    note = IMAGE_NOTE
    if image is not None and image.size is not None:
        size = f"{image.size.width}x{image.size.height}"
        note += f"\n[Kullanıcı görseli altındaki düğmeyle {size} piksel olarak indirebilir.]"
    if drawing:
        note += f"\n[Görselin tarifi: {drawing}]"
    return (TextPart(note),)


def _join(waiting: Content, question: Content) -> Content:
    """Cevapsız sorunun ardına sonraki soruyu ekler.

    model bir mesajın parçalarını bitişik birleştirir. Araya boş satır konmazsa iki soru
    tek kelime gibi okunurdu.
    """
    if not waiting:
        return question
    if not question:
        # Yalnızca görsel eklenmiş, metni yok.
        return waiting
    first, *rest = question
    return (*waiting, TextPart("\n\n" + first.text), *rest)
