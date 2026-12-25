"""Sohbetteki son görseli yeniden çizmeden başka boyutta verme (ADR 0022).

"Bunu 500x500 yap" yazılınca yeni bir görsel üretilmez, yönlendiriciye de sorulmaz. Yeni cevap
önceki görselin dosyasını gösterir, kullanıcı onu yazdığı boyutta indirir. Kredi harcanmaz.
"""

import uuid

from chat_service.application.send_message import RequestKeyReusedError, RequestReplayedError
from chat_service.domain.content import Content
from chat_service.domain.conversation import (
    AnswerInProgressError,
    NewTurn,
    RecordedRequest,
    RequestAlreadyRecordedError,
    RequestKey,
    Selection,
)
from chat_service.domain.history import DrawnImage, Turn, current_answer
from chat_service.domain.image import ImageOptions
from chat_service.domain.owner import Member
from chat_service.domain.requested_size import read_resize, with_size
from chat_service.ports.answer_limit import AnswerLimit
from chat_service.ports.conversations import ConversationRepository


class NothingToResizeError(Exception):
    """Mesaj yalnızca boyut istemiyor ya da sohbette boyutu değişecek görsel yok."""


class ResizeImage:
    def __init__(self, conversations: ConversationRepository, limit: AnswerLimit) -> None:
        self._conversations = conversations
        self._limit = limit

    async def __call__(
        self, owner: Member, conversation_id: uuid.UUID, content: Content, key: RequestKey
    ) -> uuid.UUID:
        """Tamamlanmış görsel cevabını yazar ve kimliğini döner. Yazılacak bir şey yoksa
        NothingToResizeError verir, istek o zaman her zamanki yoldan gider."""
        size = read_resize("\n".join(part.text for part in content))
        if size is None:
            raise NothingToResizeError
        recorded = await self._conversations.find_request(owner, key.key)
        if recorded is not None:
            raise _repeated(recorded, key)
        state = await self._conversations.load(owner, conversation_id)
        if state.open_answer_id is not None:
            raise AnswerInProgressError(state.open_answer_id)
        turn, image, drawn = _last_image(state.turns)
        # Görsel zaten çizildi, oranı değişmez.
        image = with_size(image, size)
        await self._limit.check(owner.person_id)
        answer = current_answer(turn.answers)
        drawing = answer.content if answer and answer.content else turn.question
        new = NewTurn(
            state.next_seq,
            uuid.uuid4(),
            content,
            uuid.uuid5(owner.scope_id, str(key.key)),
            Selection("auto", None, drawn.model_id, None, "image_generation", "none"),
            image=image,
            media_job_id=drawn.job_id,
            # "Yeniden oluştur" bu tarifi çizer, "bunu 500x500 yap" yazısını değil.
            drawing="\n".join(part.text for part in drawing),
            files_of=drawn.answer_id,
        )
        try:
            await self._conversations.add_turn(
                owner, conversation_id, new, key, after=state.latest_answer_id
            )
        except RequestAlreadyRecordedError as error:
            raise _repeated(error.recorded, key) from None
        return new.answer_id


def _last_image(turns: tuple[Turn, ...]) -> tuple[Turn, ImageOptions, DrawnImage]:
    for turn in reversed(turns):
        answer = current_answer(turn.answers)
        if turn.image is not None and answer is not None and answer.drawn is not None:
            return turn, turn.image, answer.drawn
        if turn.attached:
            # "Bunu" büyük olasılıkla kullanıcının sonradan eklediği görseldir.
            break
    raise NothingToResizeError


def _repeated(recorded: RecordedRequest, key: RequestKey) -> Exception:
    if recorded.request_hash != key.request_hash:
        return RequestKeyReusedError()
    return RequestReplayedError(recorded.answer_id)
