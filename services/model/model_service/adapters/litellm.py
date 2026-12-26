"""LiteLLM'in akan cevabının okunması (ports/model_gateway.py arayüzünün gerçek hali).

Cevap OpenAI biçiminde gelir: her satır "data: {...}" ile başlar, sonuncusu "data: [DONE]" olur.
LiteLLM yarıda kopan cevaptan sonra da [DONE] gönderir. Bu yüzden cevap yalnızca bitiş nedeni
geldiyse ve hata satırı yoksa tamamlanmış sayılır.

Aramalı cevap başka bir uçtan gelir, onu adapters/litellm_responses.py okur.
"""

import logging
from collections.abc import AsyncGenerator, AsyncIterator, Callable, Sequence
from contextlib import aclosing
from typing import Any

import httpx2
from codit_platform.http_client import (
    CircuitOpenError,
    FirstData,
    ServiceClient,
    ServiceUnavailableError,
)
from pydantic import BaseModel, ValidationError

from model_service.adapters.litellm_responses import (
    IMAGE_DETAIL,
    RESPONSES_PATH,
    image_url,
    responses_body,
    responses_parts,
)
from model_service.adapters.sse_lines import SilenceLimit, sse_data
from model_service.domain.completion import (
    Finished,
    FinishReason,
    ProviderError,
    ProviderErrorKind,
    StreamPart,
    TextChunk,
)
from model_service.domain.message import ChatMessage
from model_service.domain.selection import ReasoningEffort
from model_service.domain.usage import TokenUsage

logger = logging.getLogger(__name__)

CHAT_PATH = "/v1/chat/completions"

# Model bu kadar süre hiçbir şey göndermezse cevap vermiyor sayılır (contracts/openapi/model.yaml).
SILENCE_TIMEOUT_SECONDS = 60.0

_FINISH_REASONS: dict[str, FinishReason] = {"length": "length", "content_filter": "content_filter"}

# Durum kodunun hata türü. Burada olmayan 4xx kodları "rejected", 5xx kodları "transient" olur.
_STATUS_KINDS: dict[int, ProviderErrorKind] = {
    401: "key_rejected",
    402: "key_rejected",
    403: "model_refused",
    404: "model_refused",
    # LiteLLM sağlayıcıyı beklerken süresi dolunca 408 döner.
    408: "interrupted",
    429: "transient",
    504: "interrupted",
}

# Sağlayıcının isteği işlemeden reddettiği kodlar. Diğerlerinde ücret alınmış olabilir.
_UNBILLED_STATUSES = frozenset({400, 401, 402, 403, 404, 405, 409, 413, 415, 422, 429})


class _Delta(BaseModel):
    content: str | None = None


class _Choice(BaseModel):
    delta: _Delta = _Delta()
    finish_reason: str | None = None


class _PromptDetails(BaseModel):
    cached_tokens: int | None = None
    cache_creation_tokens: int | None = None


class _CompletionDetails(BaseModel):
    reasoning_tokens: int | None = None
    text_tokens: int | None = None

    def reported_reasoning(self) -> int | None:
        """Sağlayıcının bildirdiği düşünme miktarı, bildirmediyse None.

        Sağlayıcı bildirmediğinde LiteLLM (v1.113.1) 0 yazar ve yanına text_tokens ekler. Öyle
        gelen 0 "düşünmedi" değil "bilinmiyor" demektir.
        """
        if self.reasoning_tokens == 0 and self.text_tokens is not None:
            return None
        return self.reasoning_tokens


class _Usage(BaseModel):
    prompt_tokens: int
    completion_tokens: int
    prompt_tokens_details: _PromptDetails | None = None
    completion_tokens_details: _CompletionDetails | None = None

    def to_domain(self) -> TokenUsage:
        """Sağlayıcı sayı göndermezse LiteLLM tahmin eder ve bunu söylemez.

        OpenAI iki ayrıntıyı da gönderir, tahminde ise ikisi de yoktur. Ayrıntı göndermeyen bir
        sağlayıcının gerçek sayısı da tahmin görünür. LiteLLM'in sürümü değişince bu kural
        scripts/litellm_usage_check.py ile yeniden denenir.
        """
        details = self.prompt_tokens_details or _PromptDetails()
        completion = self.completion_tokens_details or _CompletionDetails()
        reasoning = completion.reported_reasoning()
        return TokenUsage(
            input_tokens=self.prompt_tokens,
            output_tokens=self.completion_tokens,
            cached_input_tokens=details.cached_tokens or 0,
            cache_write_tokens=details.cache_creation_tokens or 0,
            reasoning_tokens=reasoning,
            counted_by_gateway=reasoning is None and self.prompt_tokens_details is None,
        )


def token_usage(data: dict[str, Any]) -> TokenUsage:
    """LiteLLM'in gönderdiği usage nesnesinin token sayıları."""
    return _Usage.model_validate(data).to_domain()


class _Chunk(BaseModel):
    """Akıştaki bir satır. Kullanmadığımız alanlar yok sayılır."""

    choices: list[_Choice] = []
    usage: _Usage | None = None
    error: Any = None


class _ListedModel(BaseModel):
    id: str


class _ModelList(BaseModel):
    data: list[_ListedModel]


class MasterKey:
    """LiteLLM'in anahtarını her isteğe ekler (http_client.TokenSource). Süresi dolmaz."""

    def __init__(self, key: str) -> None:
        self._key = key

    async def token(self) -> str:
        return self._key

    def invalidate(self, token: str) -> bool:
        """Anahtar reddedildiyse ayar yanlıştır, yenisi alınamaz ve istek tekrarlanmaz.

        LiteLLM 401'den sonra modeli 5 saniye dinlendirir. Tekrar 429 alır, asıl hatayı örterdi.
        """
        return False


class LiteLLMGateway:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        *,
        silence_timeout: float = SILENCE_TIMEOUT_SECONDS,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url
        self._key = MasterKey(api_key)
        self._silence_timeout = silence_timeout
        self._transport = transport
        self._clients: dict[str, ServiceClient] = {}
        self._directory = ServiceClient("litellm", base_url, auth=self._key, transport=transport)

    async def aclose(self) -> None:
        for client in self._clients.values():
            await client.aclose()
        await self._directory.aclose()

    async def knows(self, model: str, *, retry: bool = True) -> bool:
        response = await self._directory.get("/v1/models", retry=retry)
        if response.status_code != 200:
            # Modele istek gitmez. Hata modelde değil LiteLLM'de ya da ayarımızdadır.
            logger.error("litellm.list_refused", extra={"status": response.status_code})
            raise ServiceUnavailableError(self._directory.service)
        listed = _ModelList.model_validate_json(response.content)
        return any(item.id == model for item in listed.data)

    async def stream(
        self,
        model: str,
        system_prompt: str,
        messages: Sequence[ChatMessage],
        max_output_tokens: int,
        reasoning_effort: ReasoningEffort | None,
        max_searches: int = 0,
        cache_prompt: bool = False,
        first_silence: float | None = None,
    ) -> AsyncGenerator[StreamPart]:
        settings = (model, system_prompt, messages, max_output_tokens, reasoning_effort)
        if max_searches:
            path, read = RESPONSES_PATH, responses_parts
            body = responses_body(*settings, max_searches)
        else:
            path, read = CHAT_PATH, _chat_parts
            body = chat_body(*settings, cache_prompt=cache_prompt)
        # Çağıran akışı yarıda bırakırsa içerideki istek de hemen kapanır.
        async with aclosing(self._parts(model, path, body, read, first_silence)) as parts:
            async for part in parts:
                yield part

    async def ask_json(
        self,
        model: str,
        system_prompt: str,
        messages: Sequence[ChatMessage],
        max_output_tokens: int,
        reasoning_effort: ReasoningEffort | None,
        schema: dict[str, Any],
    ) -> tuple[str, Finished]:
        body = chat_body(model, system_prompt, messages, max_output_tokens, reasoning_effort)
        body["response_format"] = {
            "type": "json_schema",
            "json_schema": {"name": "answer", "strict": True, "schema": schema},
        }
        texts: list[str] = []
        async with aclosing(self._parts(model, CHAT_PATH, body, _chat_parts)) as parts:
            async for part in parts:
                if isinstance(part, TextChunk):
                    texts.append(part.text)
                elif isinstance(part, Finished):
                    return "".join(texts), part
        # _parts yarıda kalan cevapta kendisi hata verir, buraya gelinmez.
        raise ProviderError("unfinished", "interrupted")

    async def _parts(
        self,
        model: str,
        path: str,
        body: dict[str, Any],
        read: Callable[[AsyncIterator[bytes]], AsyncIterator[StreamPart]],
        first_silence: float | None = None,
    ) -> AsyncGenerator[StreamPart]:
        limit, first_data = SilenceLimit(first_silence), FirstData()
        try:
            async with self._client(model).stream(
                "POST", path, json=body, open_timeout=first_silence, first_data=first_data
            ) as response:
                if response.status_code != 200:
                    raise _status_error(response.status_code)
                async for part in read(sse_data(response, limit)):
                    limit.lift()
                    first_data.arrived()
                    yield part
                    if isinstance(part, Finished):
                        return
        except CircuitOpenError as error:
            raise ProviderError("circuit_open", "circuit_open", may_be_billed=False) from error
        except ServiceUnavailableError as error:
            # Akış açılamadı. Asıl ağ hatası zincirdedir.
            raise network_error(error.__cause__ or error) from error
        except httpx2.TransportError as error:
            raise network_error(error) from error
        raise ProviderError("unfinished", "interrupted")

    def _client(self, model: str) -> ServiceClient:
        """Her modelin ayrı istemcisi, yani ayrı devre kesicisi vardır.

        Devre ortak olsaydı susan bir model bütün modelleri kapatırdı. Adlar katalogdan
        geldiği için istemci sayısı sınırlıdır.

        LiteLLM sağlayıcının 503'ünü aynen iletir. Bu cevap LiteLLM'in ayakta olduğunu gösterir
        ve hata modelin tek bir hesabında olabilir. Devreyi açsaydı sağlam hesap da kapanırdı.
        """
        client = self._clients.get(model)
        if client is None:
            client = self._clients[model] = ServiceClient(
                f"litellm/{model}",
                self._base_url,
                stream_read_timeout=self._silence_timeout,
                transient_statuses=frozenset(),
                auth=self._key,
                transport=self._transport,
            )
        return client


def chat_body(
    model: str,
    system_prompt: str,
    messages: Sequence[ChatMessage],
    max_output_tokens: int,
    reasoning_effort: ReasoningEffort | None,
    *,
    cache_prompt: bool = False,
) -> dict[str, Any]:
    """Aramasız isteğin gövdesi. scripts/litellm_claude_check.py de bunu gönderir."""
    sent: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        *({"role": message.role, "content": _content(message)} for message in messages),
    ]
    if cache_prompt:
        # Sistem promptu bütün sohbetlerde, son mesaja kadarki geçmiş bu sohbette aynıdır.
        for item in (sent[0], sent[-1]):
            item["content"] = _marked(item["content"])
    body: dict[str, Any] = {
        "model": model,
        "messages": sent,
        "max_tokens": max_output_tokens,
        "stream": True,
        "stream_options": {"include_usage": True},
        # false gönderilmezse OpenAI cevabı kendinde saklayabilir. Alanı tanımayan firmaların
        # satırlarında LiteLLM onu çıkarır (infra/litellm/config.yaml).
        "store": False,
    }
    # Boş ayar null olarak da gönderilmez, o zaman sağlayıcının varsayılanı geçerli olur.
    if reasoning_effort is not None:
        body["reasoning_effort"] = reasoning_effort
    return body


def _marked(content: str | list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Önbelleğe bu mesajın sonuna kadar yazılsın diye son parçayı işaretler.

    İşaret mesajın kendisine konsaydı LiteLLM (v1.114.2) onu görselli mesajda sessizce atardı.
    """
    parts = [{"type": "text", "text": content}] if isinstance(content, str) else content
    return [*parts[:-1], parts[-1] | {"cache_control": {"type": "ephemeral"}}]


def _content(message: ChatMessage) -> str | list[dict[str, Any]]:
    if not message.images:
        return message.text
    images = [
        {"type": "image_url", "image_url": {"url": image_url(image), "detail": IMAGE_DETAIL}}
        for image in message.images
    ]
    # Metinsiz mesajda boş metin gönderilmez, bazı sağlayıcılar onu reddeder.
    return images + ([{"type": "text", "text": message.text}] if message.text else [])


def _status_error(status: int) -> ProviderError:
    kind = _STATUS_KINDS.get(status, "rejected" if 400 <= status < 500 else "transient")
    return ProviderError(str(status), kind, may_be_billed=status not in _UNBILLED_STATUSES)


def network_error(error: BaseException) -> ProviderError:
    # ConnectTimeout da bir zaman aşımıdır, ama istek gitmeden olur.
    not_sent = isinstance(error, httpx2.ConnectError | httpx2.ConnectTimeout)
    kind: ProviderErrorKind = "transient" if not_sent else "interrupted"
    return ProviderError(type(error).__name__, kind, may_be_billed=not not_sent)


async def _chat_parts(lines: AsyncIterator[bytes]) -> AsyncIterator[StreamPart]:
    finish_reason: str | None = None
    usage: TokenUsage | None = None
    async for chunk in _chunks(lines):
        if chunk.usage is not None:
            usage = chunk.usage.to_domain()
        for choice in chunk.choices:
            finish_reason = choice.finish_reason or finish_reason
            if choice.delta.content:
                yield TextChunk(choice.delta.content)
    if finish_reason is not None:
        yield Finished(_FINISH_REASONS.get(finish_reason, "stop"), usage)


async def _chunks(lines: AsyncIterator[bytes]) -> AsyncIterator[_Chunk]:
    async for data in lines:
        try:
            chunk = _Chunk.model_validate_json(data)
        except ValidationError:
            # Doğrulama hatası satırın kendisini, yani cevabın metnini taşır. Zincire eklenmez.
            raise ProviderError("invalid_chunk", "interrupted") from None
        if chunk.error is not None:
            raise ProviderError("stream_error", "interrupted")
        yield chunk
