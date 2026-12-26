"""model servisinin istemcisi (ports/model_service.py arayüzünün gerçek hali).

Cevap SSE ile akar: "event: delta" satırını "data: {...}" satırı izler, olaylar boş satırla ayrılır.
İki nokta ile başlayan satır (": ping") yalnızca bağlantıyı açık tutar.
"""

import base64
import dataclasses
import logging
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Mapping, Sequence
from typing import Any, Literal

import httpx2
from codit_platform.http_client import ServiceClient, ServiceTokenError, ServiceUnavailableError
from pydantic import BaseModel, ValidationError

from chat_service.domain.completion import (
    AnswerDone,
    AnswerFailed,
    AnswerPart,
    AnswerSpending,
    CompletionRequest,
    ContextTooLongError,
    CostLimitTooLowError,
    Estimate,
    FinishReason,
    KeyCost,
    LoadedImage,
    ModelCannotSeeImagesError,
    ModelNotAvailableError,
    SearchOff,
    SearchProgress,
    SearchStatus,
    TextChunk,
)
from chat_service.domain.content import WebSource
from chat_service.domain.conversation import ModelPreference, Selection
from chat_service.domain.history import AttachedImage, HistoryMessage
from chat_service.domain.route import NO_GUESS, TaskGuess
from chat_service.ports.model_service import SpendingUnavailableError

logger = logging.getLogger(__name__)

_ESTIMATE_ERRORS: dict[str, type[Exception]] = {
    "model_not_available": ModelNotAvailableError,
    "model_cannot_see_images": ModelCannotSeeImagesError,
    "context_too_long": ContextTooLongError,
    "cost_limit_too_low": CostLimitTooLowError,
}


class _Selection(BaseModel):
    selection_mode: Literal["auto", "manual", "trial"]
    requested_model_id: uuid.UUID | None
    primary_model_id: uuid.UUID
    fallback_model_id: uuid.UUID | None
    task_type: str | None
    classifier_version: str
    web_search: bool = False


class _Estimate(BaseModel):
    estimated_cost: int
    max_output_tokens: int
    selection: _Selection
    web_search_off: SearchOff | None = None


class _Delta(BaseModel):
    text: str


class _Search(BaseModel):
    status: SearchStatus


class _Result(BaseModel):
    """done ve error olaylarının ortak alanları. chat'in zaten bildiği seçim alanları okunmaz."""

    model_id: uuid.UUID
    fallback_from_model_id: uuid.UUID | None
    cost: int
    usage_estimated: bool
    system_prompt_version: str
    # Alan sonradan eklendi, eski sürümde çalışan model onu göndermez. Literal yazmadım, yoksa
    # model'e eklenen yeni bir değer biten cevabı okunamaz yapardı.
    reasoning_effort: str | None = None
    # Bunlar da sonradan eklendi ve aynı nedenle Literal değil.
    platform_cost: int = 0
    cost_notes: tuple[str, ...] | None = None
    web_search_calls: int = 0
    web_search_cost: int = 0
    web_search_per_call: int | None = None
    key_costs: tuple[KeyCost, ...] = ()
    fallback_from_cost: int = 0


class _Done(_Result):
    finish_reason: FinishReason
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int
    cache_write_tokens: int
    input_per_mtok: int
    output_per_mtok: int
    cache_read_per_mtok: int | None
    cache_write_per_mtok: int | None
    latency_ms: int
    reasoning_tokens: int | None = None
    sources: tuple[WebSource, ...] = ()


class _Error(_Result):
    code: Literal["provider_error", "timeout"]
    input_tokens: int | None
    output_tokens: int | None
    input_per_mtok: int | None
    output_per_mtok: int | None
    # Yalnızca kayıt içindir. Gelmezse hata yine okunur.
    latency_ms: int | None = None


class _Spending(BaseModel):
    state: Literal["running", "finished"]
    model_id: uuid.UUID
    fallback_from_model_id: uuid.UUID | None
    input_tokens: int | None
    output_tokens: int | None
    input_per_mtok: int | None
    output_per_mtok: int | None
    cost: int
    platform_cost: int
    cost_notes: tuple[str, ...]
    usage_estimated: bool
    latency_ms: int
    system_prompt_version: str
    reasoning_effort: str | None
    web_search_calls: int = 0
    web_search_cost: int = 0
    web_search_per_call: int | None = None
    key_costs: tuple[KeyCost, ...] = ()
    fallback_from_cost: int = 0


class HttpModelService:
    """İki istemci de chat'in servis token'ını taşıyan ServiceClient olmalıdır.

    spending ayrıdır, çünkü harcama soruları model çökünce sık sık hata alır. Aynı devre kesiciyi
    kullansalardı tek bir kopan cevap, model geri geldikten sonra bile herkesi bekletirdi.
    """

    def __init__(self, client: ServiceClient, *, spending: ServiceClient) -> None:
        self._client = client
        self._spending_client = spending

    async def estimate(
        self,
        answer_id: uuid.UUID,
        preference: ModelPreference | None,
        messages: Sequence[HistoryMessage],
        *,
        max_output_tokens: int | None = None,
        max_cost: int | None = None,
        task: TaskGuess = NO_GUESS,
        summary: str | None = None,
        earlier_task_types: Sequence[str | None] = (),
        ignore_task_rules: bool = False,
    ) -> Estimate:
        body: dict[str, Any] = {
            "message_id": str(answer_id),
            "selection_mode": "trial" if preference is None else preference.mode,
            "requested_model_id": None if preference is None else _text(preference.model_id),
            "messages": messages_json(messages),
            "summary": summary,
            "max_output_tokens": max_output_tokens,
            "max_cost": max_cost,
            # Misafir ürünü ilk cevabıyla tanıyor, onda arama hep açıktır (ADR 0017).
            "web_search": preference is None or preference.web_search,
            "task_type": task.task_type,
            "classifier_version": task.classifier_version,
            "earlier_task_types": list(earlier_task_types),
            "ignore_task_rules": ignore_task_rules,
        }
        try:
            response = await self._client.post("/internal/completions/estimate", json=body)
        except ServiceTokenError as error:
            logger.error("model.token_refused")
            raise ServiceUnavailableError(self._client.service) from error
        if response.status_code != 200:
            raise self._estimate_error(response)
        result = _Estimate.model_validate_json(response.content)
        selection = result.selection
        return Estimate(
            cost=result.estimated_cost,
            max_output_tokens=result.max_output_tokens,
            selection=Selection(
                mode=selection.selection_mode,
                **selection.model_dump(exclude={"selection_mode"}),
            ),
            web_search_off=result.web_search_off,
        )

    def _estimate_error(self, response: httpx2.Response) -> Exception:
        code = response.json().get("code") if response.status_code == 422 else None
        if code in _ESTIMATE_ERRORS:
            return _ESTIMATE_ERRORS[code]()
        # Yetki ya da kod hatası. Kullanıcı bunu düzeltemez, ona 503 döner.
        logger.error("model.estimate_refused", extra={"status": response.status_code, "code": code})
        return ServiceUnavailableError(self._client.service)

    async def complete(self, request: CompletionRequest) -> AsyncGenerator[AnswerPart]:
        primary = request.selection.primary_model_id
        try:
            async with self._client.stream(
                "POST", "/internal/completions", json=_completion_json(request)
            ) as response:
                if response.status_code != 200:
                    logger.error(
                        "model.completion_refused",
                        extra={
                            "message_id": str(request.answer_id),
                            "status": response.status_code,
                        },
                    )
                    if response.status_code == 409:
                        # Bu mesaj için bir cevap üretilmiş, harcaması model'de yazıyor.
                        yield AnswerFailed.without_usage(primary, "model_unavailable")
                        return
                    # model sağlayıcıyı ancak 200 döndükten sonra çağırır.
                    yield AnswerFailed.not_charged(primary, "model_unavailable")
                    return
                async for event in _events(response):
                    yield event
                    if isinstance(event, AnswerDone | AnswerFailed):
                        return
        except ServiceTokenError:
            yield AnswerFailed.not_charged(primary, "model_unavailable")
            return
        except ServiceUnavailableError as error:
            if not _may_have_started(error):
                yield AnswerFailed.not_charged(primary, "model_unavailable")
                return
        except httpx2.TransportError:
            # Aşağıdaki connection_lost ile bitecek.
            pass
        logger.warning("model.connection_lost", extra={"message_id": str(request.answer_id)})
        yield AnswerFailed.without_usage(primary, "connection_lost")

    async def cancel(self, answer_id: uuid.UUID) -> None:
        reason: int | str
        try:
            response = await self._client.post(f"/internal/completions/{answer_id}/cancel")
            if response.status_code == 202:
                return
            reason = response.status_code
        except (ServiceUnavailableError, ServiceTokenError) as error:
            reason = type(error).__name__
        logger.warning(
            "model.cancel_not_delivered",
            extra={"message_id": str(answer_id), "reason": reason},
        )

    async def spending(self, answer_id: uuid.UUID) -> AnswerSpending | None:
        try:
            response = await self._spending_client.get(
                f"/internal/completions/{answer_id}/spending", retry=False
            )
        except (ServiceUnavailableError, ServiceTokenError) as error:
            raise SpendingUnavailableError(type(error).__name__) from error
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise SpendingUnavailableError(str(response.status_code))
        try:
            spending = _Spending.model_validate_json(response.content)
        except ValidationError as error:
            raise SpendingUnavailableError("unreadable") from error
        fields = spending.model_dump(exclude={"state", "key_costs"})
        return AnswerSpending(
            running=spending.state == "running", key_costs=spending.key_costs, **fields
        )


def _may_have_started(error: ServiceUnavailableError) -> bool:
    """İstek model'e ulaşmış olabilir mi? Ulaştıysa sağlayıcıyı çağırmış da olabilir.

    Ağ hatası dışındakiler (devre açık, 503, token alınamadı) model çağrılmadan biter.
    """
    cause = error.__cause__
    never_sent = (httpx2.ConnectError, httpx2.ConnectTimeout, httpx2.PoolTimeout)
    return isinstance(cause, httpx2.TransportError) and not isinstance(cause, never_sent)


def _text(value: uuid.UUID | None) -> str | None:
    return None if value is None else str(value)


def messages_json(
    messages: Sequence[HistoryMessage], images: Mapping[uuid.UUID, LoadedImage] | None = None
) -> list[dict[str, Any]]:
    """images'ta olmayan görselin yalnızca ölçüsü gider. Tahminde hiçbiri yoktur."""
    loaded = images or {}
    return [
        {
            "role": message.role,
            "content": [
                *(_image_json(image, loaded.get(image.file_id)) for image in message.attached),
                *({"type": "text", "text": part.text} for part in message.content),
            ],
        }
        for message in messages
    ]


def _image_json(image: AttachedImage, loaded: LoadedImage | None) -> dict[str, Any]:
    return {
        "type": "image",
        "width": image.width,
        "height": image.height,
        "content_type": None if loaded is None else loaded.content_type,
        "data": None if loaded is None else base64.b64encode(loaded.content).decode(),
    }


def _completion_json(request: CompletionRequest) -> dict[str, Any]:
    fields = dataclasses.asdict(request.selection)
    selection = _Selection(selection_mode=fields.pop("mode"), **fields)
    return {
        "message_id": str(request.answer_id),
        "messages": messages_json(request.messages, request.images),
        "summary": request.summary,
        "selection": selection.model_dump(mode="json"),
        "max_output_tokens": request.max_output_tokens,
        "deadline_at": request.deadline_at.isoformat(),
        "conversation_id": str(request.conversation_id),
    }


async def _events(response: httpx2.Response) -> AsyncIterator[AnswerPart]:
    name = b""
    async for line in _lines(response):
        if line.startswith(b"event:"):
            name = line.removeprefix(b"event:").strip()
        elif line.startswith(b"data:"):
            event = _parse(name, line.removeprefix(b"data:"))
            if event is None:
                # Doğrulama hatası cevabın metnini taşırdı ve log'a düşerdi, onu atıyorum.
                raise ValueError(f"model okunamayan bir olay gönderdi: {name.decode()[:20]}")
            yield event


def _parse(name: bytes, data: bytes) -> AnswerPart | None:
    try:
        match name:
            case b"delta":
                return TextChunk(_Delta.model_validate_json(data).text)
            case b"search":
                return SearchProgress(_Search.model_validate_json(data).status)
            case b"done":
                done = _Done.model_validate_json(data)
                fields = done.model_dump(exclude={"sources", "key_costs"})
                return AnswerDone(**fields, sources=done.sources, key_costs=done.key_costs)
            case b"error":
                failed = _Error.model_validate_json(data)
                fields = failed.model_dump(exclude={"key_costs"})
                return AnswerFailed(**fields, key_costs=failed.key_costs)
    except ValidationError:
        pass
    return None


async def _lines(response: httpx2.Response) -> AsyncIterator[bytes]:
    """Cevabı yalnızca \\n ile böler. aiter_lines metindeki U+2028'de de bölerdi."""
    buffer = b""
    async for part in response.aiter_bytes():
        *lines, buffer = (buffer + part).split(b"\n")
        for line in lines:
            yield line
