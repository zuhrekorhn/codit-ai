"""Cevap akıtan uçların ortak parçaları: gövdeler, SSE olayları, hataların karşılıkları.

Üyenin uçları answers.py'de, misafirinkiler trial.py'de.
"""

import hashlib
import json
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Iterator, Sequence
from contextlib import aclosing, asynccontextmanager, contextmanager
from typing import Annotated, Any, Literal

from codit_platform.problems import ProblemError
from codit_platform.telemetry import current_trace_id
from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse
from fastapi.sse import ServerSentEvent
from pydantic import BaseModel, Field, field_validator

from chat_service.api.bodies import MessageBody, WebSearchBody
from chat_service.application.answer_producer import TooManyAnswersError
from chat_service.application.answer_stream import AnswerEvent
from chat_service.application.read_messages import MessageNotFoundError, ReadMessages
from chat_service.application.send_message import (
    ImageNotAvailableError,
    MembershipRequiredError,
    RequestKeyReusedError,
    RequestReplayedError,
    StartedAnswer,
)
from chat_service.domain.completion import (
    AnswerDone,
    AnswerFailed,
    ContextTooLongError,
    FinishReason,
    ModelCannotSeeImagesError,
    ModelNotAvailableError,
    SearchOff,
    SearchProgress,
    SearchStatus,
    TextChunk,
)
from chat_service.domain.content import Content, InvalidContentError, TextPart
from chat_service.domain.conversation import (
    AnswerInProgressError,
    CannotRegenerateError,
    ConversationNotFoundError,
    RequestKey,
)
from chat_service.domain.moderation import ContentBlockedError, SelfHarmBlockedError
from chat_service.domain.owner import Owner
from chat_service.ports.answer_limit import AnswerLimitError
from chat_service.ports.credits import (
    InsufficientCreditError,
    SpendingLimitedError,
    WorkspaceClosedError,
)
from chat_service.ports.trial_allowance import (
    TrialClosedError,
    TrialExhaustedError,
    TrialSessionClaimedError,
    TrialSessionNotFoundError,
)

logger = logging.getLogger(__name__)


class UserTextPart(BaseModel):
    type: Literal["text"]
    text: str


class UserImagePart(BaseModel):
    type: Literal["image"]
    file_id: uuid.UUID


class SendMessageBody(BaseModel):
    """Yalnızca metin: misafirin mesajı ve görsel isteği."""

    content: list[UserTextPart]

    @field_validator("content", mode="before")
    @classmethod
    def _only_text(cls, value: Any) -> Any:
        return _checked_parts(value, {"text": "text"})

    def to_content(self) -> Content:
        return tuple(TextPart(part.text) for part in self.content)


class MemberMessageBody(BaseModel):
    content: list[Annotated[UserTextPart | UserImagePart, Field(discriminator="type")]]

    @field_validator("content", mode="before")
    @classmethod
    def _text_or_image(cls, value: Any) -> Any:
        return _checked_parts(value, {"text": "text", "image": "file_id"})

    def to_content(self) -> Content:
        return tuple(TextPart(part.text) for part in self.content if isinstance(part, UserTextPart))

    def file_ids(self) -> list[uuid.UUID]:
        """Eklenen görseller. İki kez gelen aynı görsel bir kez sayılır."""
        images = [part.file_id for part in self.content if isinstance(part, UserImagePart)]
        return list(dict.fromkeys(images))


def _checked_parts(value: Any, fields: dict[str, str]) -> Any:
    """Pydantic'in genel hatasından önce bakar. fields: parça türü ve zorunlu alanı.

    Bilinmeyen türün kendi hata kodu var. Eksik alanda Pydantic yola parçanın türünü de eklerdi.
    """
    for position, part in enumerate(value if isinstance(value, list) else []):
        kind = part.get("type") if isinstance(part, dict) else None
        if not isinstance(kind, str):
            continue
        if kind not in fields:
            raise _invalid(f"content[{position}].type", "unsupported_content_type")
        if fields[kind] not in part:
            raise _invalid(f"content[{position}].{fields[kind]}", "required")
    return value


class MetaData(BaseModel):
    conversation_id: uuid.UUID
    user_message_id: uuid.UUID | None
    message_id: uuid.UUID
    seq: int
    variant: int
    model_id: uuid.UUID
    shortened_by_credit: bool
    web_search_off: SearchOff | None


class DeltaData(BaseModel):
    text: str


class SearchData(BaseModel):
    status: SearchStatus


class DoneData(BaseModel):
    message_id: uuid.UUID
    status: Literal["completed", "cancelled"]
    finish_reason: FinishReason
    model_id: uuid.UUID
    web_search: WebSearchBody | None


class ErrorData(BaseModel):
    message_id: uuid.UUID
    code: str
    trace_id: str


class _AnswerReadyError(Exception):
    """Tekrarlanan isteğin cevabı zaten bitmiş. Akış açılmaz, mesaj JSON olarak döner.

    SSE ucu normal bir cevap dönemez. Bu yüzden hazır cevap, akış başlamadan istisnayla çıkar.
    """

    def __init__(self, message: MessageBody, status_code: int = 200) -> None:
        super().__init__()
        self.message = message
        self.status_code = status_code


def ready_answer(message: MessageBody, status_code: int) -> Exception:
    """Akış açmadan dönen cevap. Yeniden oluşturulan görsel de böyle döner (images.py)."""
    return _AnswerReadyError(message, status_code)


async def _on_answer_ready(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, _AnswerReadyError)  # noqa: S101 (FastAPI yalnızca bu türü yollar)
    return JSONResponse(error.message.model_dump(mode="json"), status_code=error.status_code)


def add_answer_handlers(app: FastAPI) -> None:
    app.add_exception_handler(_AnswerReadyError, _on_answer_ready)


RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "Akan cevap ya da tekrarlanan istekte mesajın son hali.",
        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/MessageBody"}}},
    }
}
IdempotencyKey = Annotated[uuid.UUID, Header()]
Events = AsyncIterator[ServerSentEvent]


async def prepared(
    read: ReadMessages, owner: Owner, starting: Awaitable[StartedAnswer]
) -> StartedAnswer:
    try:
        with answer_problems():
            return await starting
    except RequestReplayedError as error:
        raise await _replay(read, owner, error.answer_id) from None


def request_key(
    key: uuid.UUID, path: str, ids: Sequence[uuid.UUID], body: BaseModel | None
) -> RequestKey:
    """Aynı anahtarın aynı istekle gelip gelmediği bu hash'le anlaşılır (README, 3. bölüm)."""
    content = None if body is None else body.model_dump(mode="json")
    request = ["POST", path, [str(id_) for id_ in ids], content]
    return RequestKey(key, hashlib.sha256(json.dumps(request).encode()).hexdigest())


async def _replay(read: ReadMessages, owner: Owner, answer_id: uuid.UUID) -> Exception:
    try:
        message = await read.one(owner, answer_id)
    except MessageNotFoundError:
        # İlk istekten sonra sohbet silinmiş.
        return ProblemError(404, "not_found")
    # Bekleyen görsel mesajı olduğu gibi döner, arayüz onu okuyarak bekler (sendImageMessage).
    if message.is_open and message.image is None:
        return _conflict("request_in_progress", answer_id)
    return _AnswerReadyError(MessageBody.of(message))


# Akıştan önceki hataların sözleşmedeki karşılıkları. Cevapta ek bilgi taşıyanlar
# answer_problems'ta.
_PLAIN_PROBLEMS: dict[type[Exception], tuple[int, str]] = {
    ConversationNotFoundError: (404, "not_found"),
    MessageNotFoundError: (404, "not_found"),
    RequestKeyReusedError: (422, "idempotency_key_reused"),
    ModelNotAvailableError: (422, "model_not_available"),
    ModelCannotSeeImagesError: (422, "model_cannot_see_images"),
    ImageNotAvailableError: (422, "image_not_available"),
    ContentBlockedError: (422, "content_blocked"),
    SelfHarmBlockedError: (422, "content_blocked_self_harm"),
    ContextTooLongError: (422, "context_too_long"),
    InsufficientCreditError: (402, "insufficient_credit"),
    # Hesabı silinmiş kullanıcının yapabileceği tek şey yeniden giriş yapmak.
    WorkspaceClosedError: (401, "unauthenticated"),
    MembershipRequiredError: (403, "membership_required"),
    TrialClosedError: (403, "trial_closed"),
    TrialExhaustedError: (429, "trial_exhausted"),
    TrialSessionClaimedError: (401, "trial_session_claimed"),
    TrialSessionNotFoundError: (401, "unauthenticated"),
}


@contextmanager
def answer_problems() -> Iterator[None]:
    """Cevap isteyen uçların ortak hata karşılıkları. Görsel uçları da kullanır (images.py)."""
    try:
        yield
    except tuple(_PLAIN_PROBLEMS) as error:
        raise ProblemError(*_PLAIN_PROBLEMS[type(error)]) from None
    except InvalidContentError as error:
        field = "content" if error.part is None else f"content[{error.part}].text"
        raise _invalid(field, error.code, limit=error.limit) from None
    except AnswerInProgressError as error:
        raise _conflict("answer_in_progress", error.answer_id) from None
    except CannotRegenerateError as error:
        raise _conflict("cannot_regenerate", error.message_id) from None
    except AnswerLimitError as error:
        headers = {"Retry-After": str(error.retry_after)}
        raise ProblemError(429, "rate_limited", headers=headers) from None
    except SpendingLimitedError as error:
        headers = {} if error.retry_after is None else {"Retry-After": error.retry_after}
        raise ProblemError(429, error.code, headers=headers) from None
    except TooManyAnswersError:
        logger.warning("answer.limit_reached")
        raise ProblemError(503, "service_unavailable") from None


def _invalid(field: str, code: str, *, limit: int | None = None) -> ProblemError:
    errors = [{"field": field, "code": code} | ({} if limit is None else {"limit": limit})]
    return ProblemError(422, "validation_failed", extra={"errors": errors})


def _conflict(code: str, message_id: uuid.UUID) -> ProblemError:
    return ProblemError(409, code, extra={"message_id": str(message_id)})


@asynccontextmanager
async def viewing(started: StartedAnswer) -> AsyncIterator[Events]:
    """İsteğin izlediği akış. Bağlantı kopunca yalnızca izleme biter, cevabın üretimi sürer."""
    # İz, akış sürerken değil burada okunur. Burada isteğin izi kesin açıktır.
    trace_id = current_trace_id() or "0" * 32
    async with aclosing(started.stream.events()) as events:

        async def to_sse() -> Events:
            yield ServerSentEvent(event="meta", data=_meta(started))
            async for event in events:
                yield _to_sse(event, started.answer_id, trace_id)

        yield to_sse()


def _meta(started: StartedAnswer) -> MetaData:
    return MetaData(
        conversation_id=started.conversation_id,
        user_message_id=started.question_id,
        message_id=started.answer_id,
        seq=started.seq,
        variant=started.variant,
        model_id=started.model_id,
        shortened_by_credit=started.is_shortened,
        web_search_off=started.web_search_off,
    )


def _to_sse(event: AnswerEvent, answer_id: uuid.UUID, trace_id: str) -> ServerSentEvent:
    match event:
        case TextChunk():
            return ServerSentEvent(event="delta", data=DeltaData(text=event.text))
        case SearchProgress():
            return ServerSentEvent(event="search", data=SearchData(status=event.status))
        case AnswerDone():
            done = DoneData(
                message_id=answer_id,
                status="cancelled" if event.finish_reason == "cancelled" else "completed",
                finish_reason=event.finish_reason,
                model_id=event.model_id,
                web_search=WebSearchBody.of(event.web_search),
            )
            return ServerSentEvent(event="done", data=done)
        case AnswerFailed():
            error = ErrorData(message_id=answer_id, code=event.code, trace_id=trace_id)
            return ServerSentEvent(event="error", data=error)
