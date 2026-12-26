"""/internal/completions uçları, yalnızca chat çağırır. Sözleşmesi contracts/openapi/model.yaml."""

import dataclasses
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import Annotated, Literal, Self

from codit_platform.auth import calling_service
from codit_platform.problems import ProblemError
from fastapi import APIRouter, Depends, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationInfo, field_validator

from model_service.application.cancel_completion import CancelCompletion
from model_service.application.completion_spending import ReadSpending
from model_service.application.create_completion import (
    Completion,
    CompletionEvent,
    CompletionExistsError,
    CompletionRequest,
    CreateCompletion,
    SystemPromptMissingError,
    UnknownModelError,
)
from model_service.application.estimate_completion import EstimateCompletion
from model_service.application.route_message import RouteMessage
from model_service.application.summarize_conversation import (
    SummarizeConversation,
    SummaryFailedError,
)
from model_service.domain.completion import (
    CompletionDone,
    CompletionFailed,
    FailureCode,
    FinishReason,
    TextChunk,
)
from model_service.domain.extra_cost import CostNote
from model_service.domain.history import ContextTooLongError
from model_service.domain.message import ChatMessage, ImageType, InputImage, Role
from model_service.domain.selection import (
    NO_CLASSIFIER,
    AnswerLimits,
    CostLimitTooLowError,
    ModelCannotSeeImagesError,
    ModelNotAvailableError,
    ReasoningEffort,
    RoutingUnavailableError,
    SearchOff,
    SelectionMode,
)
from model_service.domain.task_type import TaskGuess
from model_service.domain.web_search import SearchStep
from model_service.ports.cancellations import CancellationsUnavailableError
from model_service.ports.claims import ClaimsUnavailableError
from model_service.ports.spendings import SpendingsUnavailableError

logger = logging.getLogger(__name__)

_Int64 = Annotated[int, Field(json_schema_extra={"format": "int64"})]


class TextPart(BaseModel):
    type: Literal["text"]
    text: str


class ImagePart(BaseModel):
    type: Literal["image"]
    width: Annotated[int, Field(ge=1)]
    height: Annotated[int, Field(ge=1)]
    content_type: ImageType | None
    data: Annotated[str | None, Field(repr=False)]

    @field_validator("data")
    @classmethod
    def _has_type(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is not None and info.data.get("content_type") is None:
            raise ValueError("content_type is required with data")
        return value


class TextMessage(BaseModel):
    """Yalnızca metin. Yönlendirme ve özet görselin kendisini almaz."""

    role: Role
    content: list[TextPart]

    def to_domain(self) -> ChatMessage:
        return ChatMessage(self.role, "".join(part.text for part in self.content))


class HistoryMessage(BaseModel):
    role: Role
    content: list[Annotated[TextPart | ImagePart, Field(discriminator="type")]]

    def to_domain(self) -> ChatMessage:
        return ChatMessage(
            self.role,
            "".join(part.text for part in self.content if isinstance(part, TextPart)),
            tuple(
                InputImage(part.width, part.height, part.content_type, part.data)
                for part in self.content
                if isinstance(part, ImagePart)
            ),
        )


class EstimateRequest(BaseModel):
    message_id: uuid.UUID
    selection_mode: SelectionMode
    requested_model_id: uuid.UUID | None
    messages: Annotated[list[HistoryMessage], Field(min_length=1)]
    max_output_tokens: Annotated[int, Field(ge=1)] | None = None
    max_cost: Annotated[_Int64, Field(ge=0, le=2**63 - 1)] | None = None
    web_search: bool = False
    # Tür burada denetlenmez. chat'in yeni sürümü yeni bir tür gönderirse cevap yine üretilmeli.
    task_type: str | None = None
    classifier_version: str = NO_CLASSIFIER
    summary: str | None = None
    earlier_task_types: list[str | None] = []
    ignore_task_rules: bool = False

    @field_validator("requested_model_id")
    @classmethod
    def _only_in_manual(cls, value: uuid.UUID | None, info: ValidationInfo) -> uuid.UUID | None:
        mode = info.data.get("selection_mode")
        # mode yoksa kendisi geçersizdir, hata zaten o alana yazılır.
        if mode is not None and (mode == "manual") != (value is not None):
            raise ValueError("requested_model_id must be set only in manual mode")
        return value


class SelectionBody(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    selection_mode: SelectionMode
    requested_model_id: uuid.UUID | None
    primary_model_id: uuid.UUID
    fallback_model_id: uuid.UUID | None
    task_type: str | None
    classifier_version: str
    web_search: bool = False


class EstimateResult(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    estimated_cost: _Int64
    max_output_tokens: int
    selection: SelectionBody
    web_search_off: SearchOff | None


class CompletionBody(BaseModel):
    message_id: uuid.UUID
    messages: Annotated[list[HistoryMessage], Field(min_length=1)]
    selection: SelectionBody
    max_output_tokens: Annotated[int, Field(ge=1)]
    deadline_at: AwareDatetime
    summary: str | None = None
    conversation_id: uuid.UUID | None = None

    def to_request(self) -> CompletionRequest:
        return CompletionRequest(
            message_id=self.message_id,
            messages=[message.to_domain() for message in self.messages],
            primary_model_id=self.selection.primary_model_id,
            fallback_model_id=self.selection.fallback_model_id,
            max_output_tokens=self.max_output_tokens,
            deadline_at=self.deadline_at,
            web_search=self.selection.web_search,
            summary=self.summary,
            conversation_id=self.conversation_id,
        )


class DeltaData(BaseModel):
    text: str


class SearchData(BaseModel):
    """Aramanın durumu. Aranan metin gönderilmez."""

    status: Literal["started", "done", "failed"]


class SourceData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    url: str
    title: str


class KeyCostData(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key_id: uuid.UUID
    cost: _Int64


class _ResultData(BaseModel):
    """done ve error olaylarının ortak alanları. Seçim bilgisi istekten aynen geri döner."""

    model_id: uuid.UUID
    fallback_from_model_id: uuid.UUID | None
    cost: int
    platform_cost: int
    cost_notes: list[CostNote]
    usage_estimated: bool
    latency_ms: int
    selection_mode: SelectionMode
    requested_model_id: uuid.UUID | None
    task_type: str | None
    classifier_version: str
    system_prompt_version: str
    reasoning_effort: ReasoningEffort | None
    web_search_calls: int
    web_search_cost: int
    web_search_per_call: int | None
    key_costs: list[KeyCostData]
    fallback_from_cost: int


def _result_fields(
    result: CompletionDone | CompletionFailed, selection: SelectionBody
) -> dict[str, object]:
    return {
        "model_id": result.model_id,
        "fallback_from_model_id": result.fallback_from_model_id,
        "cost": result.cost,
        "platform_cost": result.platform_cost,
        "cost_notes": list(result.cost_notes),
        "usage_estimated": result.usage_estimated,
        "latency_ms": result.latency_ms,
        "system_prompt_version": result.system_prompt_version,
        "reasoning_effort": result.reasoning_effort,
        "web_search_calls": result.search.calls,
        "web_search_cost": result.search.cost,
        "web_search_per_call": result.search.per_call,
        "key_costs": list(result.key_costs),
        "fallback_from_cost": result.fallback_from_cost,
        **selection.model_dump(
            include={"selection_mode", "requested_model_id", "task_type", "classifier_version"}
        ),
    }


class DoneData(_ResultData):
    finish_reason: FinishReason
    input_tokens: int
    output_tokens: int
    reasoning_tokens: int | None
    cached_input_tokens: int
    cache_write_tokens: int
    input_per_mtok: int
    output_per_mtok: int
    cache_read_per_mtok: int | None
    cache_write_per_mtok: int | None
    sources: list[SourceData]

    @classmethod
    def of(cls, done: CompletionDone, selection: SelectionBody) -> Self:
        return cls.model_validate(
            dataclasses.asdict(done.usage)
            | dataclasses.asdict(done.price)
            # Sonra gelir: fiyattaki arama ücreti, arama yapılmadıysa null olarak döner.
            | _result_fields(done, selection)
            | {"finish_reason": done.finish_reason, "sources": list(done.sources)}
        )


class ErrorData(_ResultData):
    code: FailureCode
    input_tokens: int | None
    output_tokens: int | None
    input_per_mtok: int | None
    output_per_mtok: int | None

    @classmethod
    def of(cls, failed: CompletionFailed, selection: SelectionBody) -> Self:
        usage, price = failed.usage, failed.price
        return cls.model_validate(
            _result_fields(failed, selection)
            | {
                "code": failed.code,
                "input_tokens": usage and usage.input_tokens,
                "output_tokens": usage and usage.output_tokens,
                "input_per_mtok": price and price.input_per_mtok,
                "output_per_mtok": price and price.output_per_mtok,
            }
        )


class CompletionSpendingBody(BaseModel):
    """chat'in son olayı alamadığı cevabın harcaması. Metin dönmez."""

    model_config = ConfigDict(from_attributes=True, title="CompletionSpending")

    state: Literal["running", "finished"]
    model_id: uuid.UUID
    fallback_from_model_id: uuid.UUID | None
    input_tokens: int | None
    output_tokens: int | None
    input_per_mtok: _Int64 | None
    output_per_mtok: _Int64 | None
    cost: _Int64
    platform_cost: _Int64
    cost_notes: list[CostNote]
    usage_estimated: bool
    latency_ms: int
    system_prompt_version: str
    reasoning_effort: ReasoningEffort | None
    web_search_calls: int
    web_search_cost: _Int64
    web_search_per_call: _Int64 | None
    key_costs: list[KeyCostData]
    fallback_from_cost: _Int64


def _to_sse(event: CompletionEvent, selection: SelectionBody) -> ServerSentEvent:
    match event:
        case TextChunk():
            return ServerSentEvent(event="delta", data=DeltaData(text=event.text))
        case SearchStep():
            return ServerSentEvent(event="search", data=SearchData(status=event.status))
        case CompletionDone():
            return ServerSentEvent(event="done", data=DoneData.of(event, selection))
        case CompletionFailed():
            return ServerSentEvent(event="error", data=ErrorData.of(event, selection))


def _router() -> APIRouter:
    return APIRouter(
        prefix="/internal/completions",
        tags=["completions"],
        dependencies=[Depends(calling_service("chat"))],
    )


def estimate_router(estimate_completion: EstimateCompletion) -> APIRouter:
    router = _router()

    @router.post("/estimate", operation_id="estimateCompletion")
    async def estimate(body: EstimateRequest) -> EstimateResult:
        messages = [message.to_domain() for message in body.messages]
        try:
            result = await estimate_completion(
                body.selection_mode,
                body.requested_model_id,
                messages,
                AnswerLimits(body.max_output_tokens, body.max_cost),
                web_search=body.web_search,
                task=TaskGuess(body.task_type, body.classifier_version),
                summary=body.summary,
                earlier_task_types=body.earlier_task_types,
                ignore_task_rules=body.ignore_task_rules,
            )
        except ModelNotAvailableError:
            raise ProblemError(422, "model_not_available") from None
        except ModelCannotSeeImagesError:
            raise ProblemError(422, "model_cannot_see_images") from None
        except CostLimitTooLowError:
            raise ProblemError(422, "cost_limit_too_low") from None
        except ContextTooLongError:
            raise ProblemError(422, "context_too_long") from None
        except RoutingUnavailableError:
            # Katalog eksik, bunu kullanıcı değil admin düzeltir. Log bu yüzden hata düzeyinde.
            logger.error("routing.unavailable", extra={"selection_mode": body.selection_mode})
            raise ProblemError(503, "service_unavailable") from None
        return EstimateResult.model_validate(result)

    return router


class RouteRequestBody(BaseModel):
    messages: Annotated[list[TextMessage], Field(min_length=1)]


class RouteBody(BaseModel):
    drawing: str | None
    task_type: str | None
    classifier_version: str


def route_router(route_message: RouteMessage) -> APIRouter:
    router = _router()

    @router.post("/route", operation_id="routeMessage")
    async def route(body: RouteRequestBody) -> RouteBody:
        messages = [message.to_domain() for message in body.messages]
        result = await route_message(messages)
        return RouteBody(
            drawing=result.drawing,
            task_type=result.task.task_type,
            classifier_version=result.task.classifier_version,
        )

    return router


class SummarizeRequest(BaseModel):
    model_id: uuid.UUID
    messages: Annotated[list[TextMessage], Field(min_length=1)]


class SummaryBody(BaseModel):
    summary: Annotated[str, Field(min_length=1)] | None


def summarize_router(summarize_conversation: SummarizeConversation) -> APIRouter:
    router = _router()

    @router.post("/summarize", operation_id="summarizeConversation")
    async def summarize(body: SummarizeRequest) -> SummaryBody:
        messages = [message.to_domain() for message in body.messages]
        try:
            return SummaryBody(summary=await summarize_conversation(body.model_id, messages))
        except UnknownModelError:
            raise ProblemError(422, "validation_failed", detail="Unknown model.") from None
        except SummaryFailedError:
            raise ProblemError(503, "service_unavailable") from None
        except RoutingUnavailableError:
            logger.error("summary.no_price", extra={"model_id": str(body.model_id)})
            raise ProblemError(503, "service_unavailable") from None

    return router


async def _prepare(create_completion: CreateCompletion, body: CompletionBody) -> Completion:
    """Cevabı hazırlar, hataları sözleşmedeki durum kodlarına çevirir."""
    try:
        return await create_completion(body.to_request())
    except CompletionExistsError:
        raise ProblemError(409, "completion_exists") from None
    except UnknownModelError:
        raise ProblemError(422, "validation_failed", detail="Unknown model.") from None
    except ContextTooLongError:
        raise ProblemError(422, "context_too_long") from None
    except RoutingUnavailableError:
        logger.error("routing.unavailable", extra={"message_id": str(body.message_id)})
        raise ProblemError(503, "service_unavailable") from None
    except ClaimsUnavailableError as error:
        logger.error("claims.unavailable", extra={"error": str(error)})
        raise ProblemError(503, "service_unavailable") from None
    except SystemPromptMissingError:
        # Bunu kullanıcı değil admin düzeltir: panelden bir sürümü yayına alır.
        logger.error("system_prompt.missing", extra={"message_id": str(body.message_id)})
        raise ProblemError(503, "system_prompt_missing") from None


def completion_router(create_completion: CreateCompletion) -> APIRouter:
    router = _router()

    async def started(body: CompletionBody) -> AsyncIterator[AsyncIterator[ServerSentEvent]]:
        """Bağımlılık olduğu için buradaki hata 200'den önce döner.

        Bağlantı nasıl biterse bitsin akış burada kapanır, sağlayıcıya giden çağrı açık kalmaz.
        """
        completion = await _prepare(create_completion, body)
        async with aclosing(completion.events()) as events:
            yield (_to_sse(event, body.selection) async for event in events)

    # 15 saniyede bir giden ": ping" satırını EventSourceResponse kendisi ekler.
    @router.post("", operation_id="createCompletion", response_class=EventSourceResponse)
    async def create(
        events: Annotated[AsyncIterator[ServerSentEvent], Depends(started)],
    ) -> AsyncIterator[ServerSentEvent]:
        async for event in events:
            yield event

    return router


def cancel_router(cancel_completion: CancelCompletion) -> APIRouter:
    router = _router()

    # Cevap başlamamış ya da çoktan bitmiş olsa da 202 döner, uç bunu bilmez.
    @router.post("/{message_id}/cancel", operation_id="cancelCompletion", status_code=202)
    async def cancel(message_id: uuid.UUID) -> Response:
        try:
            await cancel_completion(message_id)
        except CancellationsUnavailableError as error:
            logger.error(
                "cancellations.unavailable",
                extra={"message_id": str(message_id), "error": str(error)},
            )
            raise ProblemError(503, "service_unavailable") from None
        return Response(status_code=202)

    return router


def spending_router(read_spending: ReadSpending) -> APIRouter:
    router = _router()

    @router.get("/{message_id}/spending", operation_id="getCompletionSpending")
    async def spending(message_id: uuid.UUID) -> CompletionSpendingBody:
        try:
            result = await read_spending(message_id)
        except SpendingsUnavailableError as error:
            logger.error(
                "spendings.unavailable",
                extra={"message_id": str(message_id), "error": str(error)},
            )
            raise ProblemError(503, "service_unavailable") from None
        if result is None:
            raise ProblemError(404, "not_found")
        return CompletionSpendingBody.model_validate(result)

    return router
