"""Mesajları okuma, durdurma, beğenme ve şikâyet etme uçları.

Sözleşmesi contracts/openapi/chat.yaml.
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any

from codit_platform.cursors import from_cursor, to_cursor
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field, field_validator
from pydantic_core import PydanticKnownError
from pydantic_core.core_schema import ValidationInfo

from chat_service.api.access import WorkspaceAccess
from chat_service.api.bodies import MessageBody
from chat_service.application.cancel_answer import CancelAnswer
from chat_service.application.rate_answer import RateAnswer
from chat_service.application.read_messages import MessageNotFoundError, MessagePage, ReadMessages
from chat_service.application.report_answer import ReportAnswer
from chat_service.domain.conversation import ConversationNotFoundError
from chat_service.domain.message import CannotCancelError, CannotRateError, Rating
from chat_service.domain.owner import Owner
from chat_service.domain.report import MAX_NOTE_CHARS, CannotReportError, Report, ReportReason

NOT_FOUND: dict[int | str, dict[str, Any]] = {404: {"description": "Sohbet ya da mesaj yok."}}


class MessageListBody(BaseModel):
    items: list[MessageBody]
    next_cursor: str | None


class RatingBody(BaseModel):
    # Varsayılanı yok: boş gövde, seçimi yanlışlıkla geri almasın.
    rating: Rating | None


class ReportBody(BaseModel):
    reason: ReportReason
    note: Annotated[str | None, Field(max_length=MAX_NOTE_CHARS, validate_default=True)] = None

    @field_validator("note")
    @classmethod
    def _clean(cls, note: str | None, info: ValidationInfo) -> str | None:
        note = (note or "").strip() or None
        # Notsuz "başka bir neden" hiçbir şey anlatmaz.
        if note is None and info.data.get("reason") == "other":
            raise PydanticKnownError("missing")
        return note

    def to_report(self) -> Report:
        return Report(self.reason, self.note)


def messages_router(
    read: ReadMessages, cancel: CancelAnswer, rate: RateAnswer, report: ReportAnswer
) -> APIRouter:
    router = APIRouter(prefix="/v1/workspaces/{workspace_id}", tags=["messages"])

    @router.get(
        "/conversations/{conversation_id}/messages",
        operation_id="listMessages",
        responses=NOT_FOUND,
    )
    async def list_messages(
        access: WorkspaceAccess,
        conversation_id: uuid.UUID,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        cursor: str | None = None,
        seq: Annotated[int | None, Query(ge=1)] = None,
    ) -> MessageListBody:
        if seq is None:
            return await message_page(read, access, conversation_id, limit=limit, cursor=cursor)
        with message_problems():
            versions = await read.versions(access, conversation_id, seq)
        return _page_body(versions)

    @router.get("/messages/{message_id}", operation_id="getMessage", responses=NOT_FOUND)
    async def get_message(access: WorkspaceAccess, message_id: uuid.UUID) -> MessageBody:
        with message_problems():
            return MessageBody.of(await read.one(access, message_id))

    @router.post(
        "/messages/{message_id}/cancel",
        operation_id="cancelMessage",
        status_code=202,
        responses=NOT_FOUND
        | {200: {"model": MessageBody, "description": "Cevap zaten bitmişti, son hali."}},
    )
    async def cancel_message(
        access: WorkspaceAccess, message_id: uuid.UUID, response: Response
    ) -> MessageBody:
        return await cancelled_message(cancel, access, message_id, response)

    @router.put(
        "/messages/{message_id}/rating",
        operation_id="rateMessage",
        responses=NOT_FOUND | {409: {"description": "Bu mesaj işaretlenemez."}},
    )
    async def rate_message(
        access: WorkspaceAccess, message_id: uuid.UUID, body: RatingBody
    ) -> MessageBody:
        with message_problems():
            return MessageBody.of(await rate(access, message_id, body.rating))

    @router.put(
        "/messages/{message_id}/report",
        operation_id="reportMessage",
        responses=NOT_FOUND | {409: {"description": "Bu mesaj şikâyet edilemez."}},
    )
    async def report_message(
        access: WorkspaceAccess, message_id: uuid.UUID, body: ReportBody
    ) -> MessageBody:
        with message_problems():
            return MessageBody.of(await report(access, message_id, body.to_report()))

    return router


async def message_page(
    read: ReadMessages, owner: Owner, conversation_id: uuid.UUID, *, limit: int, cursor: str | None
) -> MessageListBody:
    with message_problems():
        before_seq = None if cursor is None else from_cursor("seq", cursor, _seq)
        page = await read.page(owner, conversation_id, before_seq=before_seq, limit=limit)
    return _page_body(page)


def _page_body(page: MessagePage) -> MessageListBody:
    return MessageListBody(
        items=[MessageBody.of(message) for message in page.items],
        next_cursor=None
        if page.next_before_seq is None
        else to_cursor("seq", str(page.next_before_seq)),
    )


async def cancelled_message(
    cancel: CancelAnswer, owner: Owner, message_id: uuid.UUID, response: Response
) -> MessageBody:
    """Durdurma istendiyse 202, cevap zaten bitmişse 200."""
    with message_problems():
        message = await cancel(owner, message_id)
    if not message.is_open:
        response.status_code = 200
    return MessageBody.of(message)


@contextmanager
def message_problems() -> Iterator[None]:
    try:
        yield
    except (ConversationNotFoundError, MessageNotFoundError):
        raise ProblemError(404, "not_found") from None
    except CannotRateError:
        raise ProblemError(409, "cannot_rate") from None
    except CannotReportError:
        raise ProblemError(409, "cannot_report") from None
    except CannotCancelError:
        raise ProblemError(409, "cannot_cancel") from None


def _seq(value: str) -> int:
    # Sütun int4. Daha büyük bir sayı veritabanında hata verirdi.
    if value.isascii() and value.isdigit() and 0 < int(value) < 2**31:
        return int(value)
    raise ValueError
