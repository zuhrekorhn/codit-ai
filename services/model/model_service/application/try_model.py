"""Admin'in deneme isteği: modeli kullanıcılara açmadan önce çalışıp çalışmadığını gösterir."""

import asyncio
import logging
import time
import uuid
from contextlib import aclosing
from dataclasses import dataclass
from typing import Literal

from model_service.domain.completion import ChatMessage, Finished, ProviderError, TextChunk
from model_service.domain.managed_model import KindMismatchError, ManagedModel
from model_service.domain.selection import ReasoningEffort
from model_service.domain.usage import TokenUsage, usage_cost
from model_service.ports.managed_models import ManagedModels
from model_service.ports.model_gateway import ModelDirectory, ModelGateway

logger = logging.getLogger(__name__)

TryError = Literal[
    "unknown_model", "auth_failed", "rate_limited", "rejected", "timeout", "provider_error"
]

# Gerçek modelde her deneme ücretlidir, bu yüzden soru ve cevap kısadır. Sınır yine de geniş,
# çünkü düşünme token'ları da ondan düşer ve dar sınırda cevap boş kalırdı.
SYSTEM_PROMPT = "Kısa cevap ver."
QUESTION = "Merhaba"
MAX_OUTPUT_TOKENS = 1_000
TIME_LIMIT_SECONDS = 20.0

# ProviderError'ın nedeni ve admin'in gördüğü karşılığı. Diğer 4xx kodları rejected,
# geri kalan her neden provider_error olur.
_ERRORS: dict[str, TryError] = {
    "401": "auth_failed",
    "403": "auth_failed",
    "404": "unknown_model",
    "408": "timeout",
    "429": "rate_limited",
    "ReadTimeout": "timeout",
}


@dataclass(frozen=True)
class TryResult:
    """error None ise model cevap verdi. cost None ise tutar bilinmiyor, 0 ise ücret beklenmiyor."""

    error: TryError | None
    answer: str | None
    latency_ms: int
    usage: TokenUsage | None
    cost: int | None


class TryModel:
    def __init__(
        self, models: ManagedModels, directory: ModelDirectory, gateway: ModelGateway
    ) -> None:
        self._models = models
        self._directory = directory
        self._gateway = gateway

    async def __call__(
        self,
        model_id: uuid.UUID,
        reasoning_effort: ReasoningEffort | Literal["saved"] | None = "saved",
    ) -> TryResult:
        """Ayar "saved" ise katalogdaki kullanılır, None ise model ayarsız denenir."""
        model = await self._models.get(model_id)
        # Cevap sınırı yalnızca metin modelinde doludur (tables.py, token_limits).
        if model.max_output_tokens is None:
            raise KindMismatchError
        effort = model.reasoning_effort if reasoning_effort == "saved" else reasoning_effort
        started = time.monotonic()
        answer: str | None = None
        error: TryError | None = None
        usage: TokenUsage | None = None
        cost: int | None = None
        if not await self._directory.knows(model.gateway_model_name):
            error = "unknown_model"
            cost = 0
        else:
            try:
                async with asyncio.timeout(TIME_LIMIT_SECONDS):
                    answer, usage = await self._ask(
                        model, min(MAX_OUTPUT_TOKENS, model.max_output_tokens), effort
                    )
            except TimeoutError:
                error = "timeout"
            except ProviderError as failure:
                error = _error(failure.reason)
                cost = None if failure.may_be_billed else 0
        if usage is not None:
            cost = usage_cost(usage, model.current_price.for_tokens())
        result = TryResult(error, answer, round((time.monotonic() - started) * 1000), usage, cost)
        _log(model_id, result)
        return result

    async def _ask(
        self, model: ManagedModel, max_output_tokens: int, effort: ReasoningEffort | None
    ) -> tuple[str, TokenUsage | None]:
        question = [ChatMessage("user", QUESTION)]
        parts = self._gateway.stream(
            model.gateway_model_name, SYSTEM_PROMPT, question, max_output_tokens, effort
        )
        texts: list[str] = []
        usage: TokenUsage | None = None
        async with aclosing(parts):
            async for part in parts:
                match part:
                    case TextChunk(text):
                        texts.append(text)
                    case Finished():
                        usage = part.usage
        return "".join(texts), usage


def _log(model_id: uuid.UUID, result: TryResult) -> None:
    """Deneme usage'a henüz yazılmıyor, tutarı yalnızca burada kalır. Cevabın metni yazılmaz."""
    usage = result.usage
    logger.info(
        "model.tried",
        extra={
            "model_id": str(model_id),
            "error": result.error,
            "cost": result.cost,
            "input_tokens": usage.input_tokens if usage else None,
            "output_tokens": usage.output_tokens if usage else None,
        },
    )


def _error(reason: str) -> TryError:
    if reason in _ERRORS:
        return _ERRORS[reason]
    return "rejected" if reason.startswith("4") else "provider_error"
