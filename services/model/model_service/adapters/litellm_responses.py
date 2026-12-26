"""Aramalı cevabın akışı: LiteLLM'in /v1/responses ucu (ADR 0017).

Arama aracını yalnızca bu uç kabul ediyor. Aramasız cevap /v1/chat/completions ucundan gelir
(adapters/litellm.py). Buradaki olay adları OpenAI'ındır, LiteLLM onları olduğu gibi iletir.
"""

from collections.abc import AsyncIterator, Sequence
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ValidationError

from model_service.adapters.litellm_errors import stream_error
from model_service.domain.completion import (
    Finished,
    FinishReason,
    ProviderError,
    StreamPart,
    TextChunk,
)
from model_service.domain.message import ChatMessage, InputImage
from model_service.domain.selection import ReasoningEffort
from model_service.domain.usage import TokenUsage
from model_service.domain.web_search import SearchStep, WebSource

RESPONSES_PATH = "/v1/responses"

# Rezerv bu ayrıntının üst sınırına göre ayrılır (ADR 0021). Gönderilmezse seçimi model yapar.
IMAGE_DETAIL = "high"

_INCOMPLETE: dict[str | None, FinishReason] = {
    "max_output_tokens": "length",
    "content_filter": "content_filter",
}

MICROCENTS_PER_DOLLAR = 100_000_000


def responses_body(
    model: str,
    system_prompt: str,
    messages: Sequence[ChatMessage],
    max_output_tokens: int,
    reasoning_effort: ReasoningEffort | None,
    max_searches: int,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        # instructions alanı kullanılmaz: GPT-6.2'den beri OpenAI onu sohbetin sonuna ekliyor ve
        # her istekte tam fiyattan sayıyor. Baştaki mesaj ise önbellekten okunabiliyor.
        "input": [
            {"role": "developer", "content": system_prompt},
            *({"role": message.role, "content": _content(message)} for message in messages),
        ],
        "tools": [{"type": "web_search"}],
        "max_tool_calls": max_searches,
        "max_output_tokens": max_output_tokens,
        # false gönderilmezse OpenAI cevabı kendinde saklar.
        "store": False,
        "stream": True,
    }
    if reasoning_effort is not None:
        body["reasoning"] = {"effort": reasoning_effort}
    return body


def image_url(image: InputImage) -> str:
    return f"data:{image.content_type};base64,{image.data}"


def _content(message: ChatMessage) -> str | list[dict[str, Any]]:
    if not message.images:
        return message.text
    images = [
        {"type": "input_image", "image_url": image_url(image), "detail": IMAGE_DETAIL}
        for image in message.images
    ]
    return images + ([{"type": "input_text", "text": message.text}] if message.text else [])


class _Action(BaseModel):
    """Aramanın ne yaptığı. Aranan metin bilerek okunmaz."""

    type: str | None = None


class _Item(BaseModel):
    type: str | None = None
    status: str | None = None
    action: _Action | None = None


class _Annotation(BaseModel):
    type: str | None = None
    url: str | None = None
    title: str | None = None


class _InputDetails(BaseModel):
    cached_tokens: int | None = None
    cache_write_tokens: int | None = None


class _OutputDetails(BaseModel):
    reasoning_tokens: int | None = None


class _Usage(BaseModel):
    input_tokens: int
    output_tokens: int
    input_tokens_details: _InputDetails | None = None
    output_tokens_details: _OutputDetails | None = None
    # LiteLLM'in kendi fiyat listesiyle hesapladığı tutar, dolar.
    cost: Decimal | None = None


class _WebSearchUsage(BaseModel):
    num_requests: int | None = None


class _ToolUsage(BaseModel):
    web_search: _WebSearchUsage | None = None


class _Incomplete(BaseModel):
    reason: str | None = None


class _Response(BaseModel):
    usage: _Usage | None = None
    tool_usage: _ToolUsage | None = None
    incomplete_details: _Incomplete | None = None
    error: Any = None


class _Event(BaseModel):
    """Akıştaki bir olay. Kullanmadığımız alanlar yok sayılır."""

    type: str | None = None
    delta: Any = None
    item: _Item | None = None
    annotation: _Annotation | None = None
    response: _Response | None = None
    error: Any = None
    # OpenAI'ın "error" olayında kod olayın kendisindedir.
    code: str | int | None = None


async def responses_parts(lines: AsyncIterator[bytes]) -> AsyncIterator[StreamPart]:
    """Son parça Finished olur. Akış ondan önce biterse çağıran cevabı yarıda kalmış sayar."""
    billed = 0
    async for event in _events(lines):
        if event.response is not None and event.type in _LAST:
            yield _finished(event.response, billed)
            return
        part = _part(event)
        if isinstance(part, SearchStep) and part.is_billed:
            billed += 1
        if part is not None:
            yield part


_LAST = frozenset({"response.completed", "response.incomplete"})


async def _events(lines: AsyncIterator[bytes]) -> AsyncIterator[_Event]:
    async for data in lines:
        try:
            event = _Event.model_validate_json(data)
        except ValidationError:
            # Doğrulama hatası satırın kendisini, yani cevabın metnini taşır. Zincire eklenmez.
            raise ProviderError("invalid_chunk", "interrupted") from None
        if event.error is not None or event.type in ("error", "response.failed"):
            raise stream_error(_reported(event))
        yield event


def _reported(event: _Event) -> Any:
    if event.error is not None:
        return event.error
    if event.response is not None and event.response.error is not None:
        return event.response.error
    return {"code": event.code}


def _part(event: _Event) -> StreamPart | None:
    match event.type:
        # Modelin reddederken yazdığı cümle de cevabın metnidir.
        case "response.output_text.delta" | "response.refusal.delta":
            return TextChunk(event.delta) if isinstance(event.delta, str) and event.delta else None
        case "response.web_search_call.in_progress":
            return SearchStep("started")
        case "response.output_item.done" if event.item and event.item.type == "web_search_call":
            return _search_ended(event.item)
        case "response.output_text.annotation.added" if event.annotation:
            return _source(event.annotation)
    return None


def _search_ended(item: _Item) -> SearchStep:
    """max_tool_calls'ı aşan arama "completed" olmadan biter ve ücreti alınmaz."""
    if item.status != "completed":
        return SearchStep("failed")
    # Sayfa açmanın ve sayfada aramanın ayrı ücreti yok. Türü yazmayan arama ücretli sayılır.
    return SearchStep("done", is_billed=item.action is None or item.action.type in (None, "search"))


def _source(annotation: _Annotation) -> WebSource | None:
    if annotation.type != "url_citation" or annotation.url is None:
        return None
    return WebSource.of(annotation.url, annotation.title or "")


def _finished(response: _Response, billed: int) -> Finished:
    reason: FinishReason = "stop"
    if response.incomplete_details is not None:
        reason = _INCOMPLETE.get(response.incomplete_details.reason, "length")
    if response.usage is None:
        return Finished(reason, None)
    counter = response.tool_usage and response.tool_usage.web_search
    reported = counter.num_requests if counter else None
    usage = response.usage
    read = usage.input_tokens_details or _InputDetails()
    written = usage.output_tokens_details or _OutputDetails()
    return Finished(
        reason,
        TokenUsage(
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cached_input_tokens=read.cached_tokens or 0,
            cache_write_tokens=read.cache_write_tokens or 0,
            reasoning_tokens=written.reasoning_tokens,
            # Fatura sağlayıcının sayacına göre kesilir. Sayaç gelmezse biten aramalar sayılır.
            web_search_calls=billed if reported is None else reported,
        ),
        # LiteLLM fiyatını bilmediği modelde 0 yazar, o zaman karşılaştıracak tutar yoktur.
        gateway_cost=round(usage.cost * MICROCENTS_PER_DOLLAR) if usage.cost else None,
    )
