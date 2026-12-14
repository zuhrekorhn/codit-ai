"""Admin'in deneme isteği: modeli kullanıcılara açmadan önce çalışıp çalışmadığını gösterir."""

import asyncio
import logging
import time
import uuid
from contextlib import aclosing
from dataclasses import dataclass
from typing import Literal

from model_service.domain.completion import ChatMessage, ProviderError, TextChunk
from model_service.domain.managed_model import KindMismatchError, ManagedModel
from model_service.ports.managed_models import ManagedModels
from model_service.ports.model_gateway import ModelDirectory, ModelGateway

logger = logging.getLogger(__name__)

TryError = Literal[
    "unknown_model", "auth_failed", "rate_limited", "rejected", "timeout", "provider_error"
]

# Gerçek modelde her deneme ücretlidir, bu yüzden soru ve cevap kısadır.
SYSTEM_PROMPT = "Kısa cevap ver."
QUESTION = "Merhaba"
MAX_OUTPUT_TOKENS = 64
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
    """error None ise model cevap verdi."""

    error: TryError | None
    answer: str | None
    latency_ms: int


class TryModel:
    def __init__(
        self, models: ManagedModels, directory: ModelDirectory, gateway: ModelGateway
    ) -> None:
        self._models = models
        self._directory = directory
        self._gateway = gateway

    async def __call__(self, model_id: uuid.UUID) -> TryResult:
        model = await self._models.get(model_id)
        # Cevap sınırı yalnızca metin modelinde doludur (tables.py, token_limits).
        if model.max_output_tokens is None:
            raise KindMismatchError
        started = time.monotonic()
        answer: str | None = None
        error: TryError | None = None
        if not await self._directory.knows(model.gateway_model_name):
            error = "unknown_model"
        else:
            try:
                async with asyncio.timeout(TIME_LIMIT_SECONDS):
                    answer = await self._ask(model, min(MAX_OUTPUT_TOKENS, model.max_output_tokens))
            except TimeoutError:
                error = "timeout"
            except ProviderError as failure:
                error = _error(failure.reason)
        # Cevabın metni log'a yazılmaz.
        logger.info("model.tried", extra={"model_id": str(model_id), "error": error})
        return TryResult(error, answer, round((time.monotonic() - started) * 1000))

    async def _ask(self, model: ManagedModel, max_output_tokens: int) -> str:
        question = [ChatMessage("user", QUESTION)]
        parts = self._gateway.stream(
            model.gateway_model_name, SYSTEM_PROMPT, question, max_output_tokens
        )
        async with aclosing(parts):
            return "".join([part.text async for part in parts if isinstance(part, TextChunk)])


def _error(reason: str) -> TryError:
    if reason in _ERRORS:
        return _ERRORS[reason]
    return "rejected" if reason.startswith("4") else "provider_error"
