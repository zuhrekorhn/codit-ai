"""Sohbet açma, mesaj gönderme ve yeniden üretme uçları (contracts/openapi/chat.yaml).

Cevap SSE ile akar.
"""

import hashlib
import json
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Sequence
from contextlib import aclosing, asynccontextmanager, contextmanager
from typing import Annotated, Any, Literal

from codit_platform.problems import ProblemError
from codit_platform.telemetry import current_trace_id
from fastapi import APIRouter, Depends, FastAPI, Header, Request
from fastapi.responses import JSONResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, field_validator

from chat_service.api.access import Access, consented_access
from chat_service.api.bodies import MessageBody
from chat_service.application.answer_producer import TooManyAnswersError
from chat_service.application.answer_stream import AnswerEvent
from chat_service.application.read_messages import MessageNotFoundError, ReadMessages
from chat_service.application.send_message import (
    RequestKeyReusedError,
    RequestReplayedError,
    SendMessage,
    StartedAnswer,
)
from chat_service.domain.completion import (
    AnswerDone,
    AnswerFailed,
    ContextTooLongError,
    FinishReason,
    ModelNotAvailableError,
    TextChunk,
)
from chat_service.domain.content import Content, InvalidContentError, TextPart
from chat_service.domain.conversation import (
    AnswerInProgressError,
    CannotRegenerateError,
    ConversationNotFoundError,
    ModelPreference,
    RequestKey,
)
from chat_service.ports.answer_limit import AnswerLimitError

logger = logging.getLogger(__name__)

CONVERSATIONS = "/v1/workspaces/{workspace_id}/conversations"
MESSAGES = CONVERSATIONS + "/{conversation_id}/messages"
REGENERATE = "/v1/workspaces/{workspace_id}/messages/{message_id}/regenerate"


class UserTextPart(BaseModel):
    type: Literal["text"]
    text: str


class SendMessageBody(BaseModel):
    content: list[UserTextPart]

    @field_validator("content", mode="before")
    @classmethod
    def _only_text(cls, value: Any) -> Any:
        """Metin olmayan parçanın kendi hata kodu var, Pydantic'in genel hatasından önce bakılır."""
        for position, part in enumerate(value if isinstance(value, list) else []):
            kind = part.get("type") if isinstance(part, dict) else None
            if isinstance(kind, str) and kind != "text":
                raise _invalid(f"content[{position}].type", "unsupported_content_type")
        return value

    def to_content(self) -> Content:
        return tuple(TextPart(part.text) for part in self.content)


class StartConversationBody(SendMessageBody):
    selection_mode: Literal["auto", "manual"] = "auto"
    selected_model_id: uuid.UUID | None = None

    def preference(self) -> ModelPreference:
        if (self.selection_mode == "manual") != (self.selected_model_id is not None):
            raise ProblemError(422, "model_required")
        return ModelPreference(self.selection_mode, self.selected_model_id)


class MetaData(BaseModel):
    conversation_id: uuid.UUID
    user_message_id: uuid.UUID | None
    message_id: uuid.UUID
    seq: int
    variant: int
    model_id: uuid.UUID


class DeltaData(BaseModel):
    text: str


class DoneData(BaseModel):
    message_id: uuid.UUID
    status: Literal["completed", "cancelled"]
    finish_reason: FinishReason
    model_id: uuid.UUID


class ErrorData(BaseModel):
    message_id: uuid.UUID
    code: str
    trace_id: str


class _AnswerReadyError(Exception):
    """Tekrarlanan isteğin cevabı zaten bitmiş. Akış açılmaz, mesaj JSON olarak döner.

    SSE ucu normal bir cevap dönemez. Bu yüzden hazır cevap, akış başlamadan istisnayla çıkar.
    """

    def __init__(self, message: MessageBody) -> None:
        super().__init__()
        self.message = message


async def _on_answer_ready(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, _AnswerReadyError)  # noqa: S101 (FastAPI yalnızca bu türü yollar)
    return JSONResponse(error.message.model_dump(mode="json"))


def add_answer_handlers(app: FastAPI) -> None:
    app.add_exception_handler(_AnswerReadyError, _on_answer_ready)


_RESPONSES: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "Akan cevap ya da tekrarlanan istekte mesajın son hali.",
        "content": {"application/json": {"schema": {"$ref": "#/components/schemas/MessageBody"}}},
    }
}
IdempotencyKey = Annotated[uuid.UUID, Header()]
Events = AsyncIterator[ServerSentEvent]


def answers_router(
    send: SendMessage, read: ReadMessages, required_consents: frozenset[str]
) -> APIRouter:
    router = APIRouter(tags=["messages"])
    consented = consented_access(required_consents)
    ConsentedAccess = Annotated[Access, Depends(consented)]  # noqa: N806 (tür takma adı)

    # Hazırlık bir bağımlılıkta yapılır, çünkü buradaki hata 200'den önce dönmelidir.
    async def started_conversation(
        access: ConsentedAccess, body: StartConversationBody, idempotency_key: IdempotencyKey
    ) -> AsyncIterator[Events]:
        key = _request_key(idempotency_key, CONVERSATIONS, [access.workspace_id], body)
        starting = send.start_conversation(
            access.workspace_id, access.user_id, body.to_content(), body.preference(), key
        )
        async with _viewing(await _prepared(read, access.workspace_id, starting)) as events:
            yield events

    async def sent_message(
        access: ConsentedAccess,
        conversation_id: uuid.UUID,
        body: SendMessageBody,
        idempotency_key: IdempotencyKey,
    ) -> AsyncIterator[Events]:
        ids = [access.workspace_id, conversation_id]
        key = _request_key(idempotency_key, MESSAGES, ids, body)
        starting = send.add_message(
            access.workspace_id, access.user_id, conversation_id, body.to_content(), key
        )
        async with _viewing(await _prepared(read, access.workspace_id, starting)) as events:
            yield events

    # 15 saniyede bir giden ": ping" satırını EventSourceResponse kendisi ekler.
    @router.post(
        CONVERSATIONS,
        operation_id="startConversation",
        response_class=EventSourceResponse,
        responses=_RESPONSES,
    )
    async def start_conversation(
        events: Annotated[Events, Depends(started_conversation)],
    ) -> Events:
        async for event in events:
            yield event

    @router.post(
        MESSAGES,
        operation_id="sendMessage",
        response_class=EventSourceResponse,
        responses=_RESPONSES,
    )
    async def send_message(events: Annotated[Events, Depends(sent_message)]) -> Events:
        async for event in events:
            yield event

    _add_regenerate(router, send, read, consented)
    return router


def _add_regenerate(
    router: APIRouter,
    send: SendMessage,
    read: ReadMessages,
    consented: Callable[..., Awaitable[Access]],
) -> None:
    async def regenerated_message(
        access: Annotated[Access, Depends(consented)],
        message_id: uuid.UUID,
        idempotency_key: IdempotencyKey,
    ) -> AsyncIterator[Events]:
        key = _request_key(idempotency_key, REGENERATE, [access.workspace_id, message_id], None)
        starting = send.regenerate(access.workspace_id, access.user_id, message_id, key)
        async with _viewing(await _prepared(read, access.workspace_id, starting)) as events:
            yield events

    @router.post(
        REGENERATE,
        operation_id="regenerateMessage",
        response_class=EventSourceResponse,
        responses=_RESPONSES,
    )
    async def regenerate_message(
        events: Annotated[Events, Depends(regenerated_message)],
    ) -> Events:
        async for event in events:
            yield event


async def _prepared(
    read: ReadMessages, workspace_id: uuid.UUID, starting: Awaitable[StartedAnswer]
) -> StartedAnswer:
    try:
        with _problems():
            return await starting
    except RequestReplayedError as error:
        raise await _replay(read, workspace_id, error.answer_id) from None


def _request_key(
    key: uuid.UUID, path: str, ids: Sequence[uuid.UUID], body: SendMessageBody | None
) -> RequestKey:
    """Aynı anahtarın aynı istekle gelip gelmediği bu hash'le anlaşılır (README, 3. bölüm)."""
    content = None if body is None else body.model_dump(mode="json")
    request = ["POST", path, [str(id_) for id_ in ids], content]
    return RequestKey(key, hashlib.sha256(json.dumps(request).encode()).hexdigest())


async def _replay(read: ReadMessages, workspace_id: uuid.UUID, answer_id: uuid.UUID) -> Exception:
    try:
        message = await read.one(workspace_id, answer_id)
    except MessageNotFoundError:
        # İlk istekten sonra sohbet silinmiş.
        return ProblemError(404, "not_found")
    if message.is_open:
        return _conflict("request_in_progress", answer_id)
    return _AnswerReadyError(MessageBody.of(message))


@contextmanager
def _problems() -> Iterator[None]:
    """Akıştan önceki hataları sözleşmedeki durum kodlarına çevirir."""
    try:
        yield
    except InvalidContentError as error:
        field = "content" if error.part is None else f"content[{error.part}].text"
        raise _invalid(field, error.code) from None
    except (ConversationNotFoundError, MessageNotFoundError):
        raise ProblemError(404, "not_found") from None
    except AnswerInProgressError as error:
        raise _conflict("answer_in_progress", error.answer_id) from None
    except CannotRegenerateError as error:
        raise _conflict("cannot_regenerate", error.message_id) from None
    except RequestKeyReusedError:
        raise ProblemError(422, "idempotency_key_reused") from None
    except ModelNotAvailableError:
        raise ProblemError(422, "model_not_available") from None
    except ContextTooLongError:
        raise ProblemError(422, "context_too_long") from None
    except AnswerLimitError as error:
        headers = {"Retry-After": str(error.retry_after)}
        raise ProblemError(429, "rate_limited", headers=headers) from None
    except TooManyAnswersError:
        logger.warning("answer.limit_reached")
        raise ProblemError(503, "service_unavailable") from None


def _invalid(field: str, code: str) -> ProblemError:
    errors = [{"field": field, "code": code}]
    return ProblemError(422, "validation_failed", extra={"errors": errors})


def _conflict(code: str, message_id: uuid.UUID) -> ProblemError:
    return ProblemError(409, code, extra={"message_id": str(message_id)})


@asynccontextmanager
async def _viewing(started: StartedAnswer) -> AsyncIterator[Events]:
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
    )


def _to_sse(event: AnswerEvent, answer_id: uuid.UUID, trace_id: str) -> ServerSentEvent:
    match event:
        case TextChunk():
            return ServerSentEvent(event="delta", data=DeltaData(text=event.text))
        case AnswerDone():
            done = DoneData(
                message_id=answer_id,
                status="cancelled" if event.finish_reason == "cancelled" else "completed",
                finish_reason=event.finish_reason,
                model_id=event.model_id,
            )
            return ServerSentEvent(event="done", data=done)
        case AnswerFailed():
            error = ErrorData(message_id=answer_id, code=event.code, trace_id=trace_id)
            return ServerSentEvent(event="error", data=error)
