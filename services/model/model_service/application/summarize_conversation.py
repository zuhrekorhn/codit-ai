"""Kullanım senaryosu: uzun sohbetin eski bir bölümünü özetler (ADR 0020).

Kuralları contracts/openapi/model.yaml'daki summarizeConversation ucundadır.
"""

import asyncio
import logging
import time
import uuid
from collections.abc import Callable, Sequence
from contextlib import aclosing
from dataclasses import replace
from datetime import UTC, datetime

from model_service.application.choose_key import KeyChooser
from model_service.application.create_completion import UnknownModelError
from model_service.domain.completion import Finished, ProviderError, TextChunk
from model_service.domain.conversation_summary import (
    INSTRUCTIONS,
    MAX_OUTPUT_TOKENS,
    is_too_short,
    question,
)
from model_service.domain.key_choice import KeyRoute
from model_service.domain.managed_rule import SUMMARY_RULE
from model_service.domain.message import ChatMessage
from model_service.domain.model_try import ModelTry, try_error
from model_service.domain.pricing import price_at
from model_service.domain.selection import CatalogModel, RoutingUnavailableError, is_selectable
from model_service.ports.catalog import Catalog
from model_service.ports.model_gateway import ModelGateway
from model_service.ports.try_events import TryEvents

logger = logging.getLogger(__name__)

# Kullanıcı beklemez. Olayın sonucu beklediği süreden (try_events.RESULT_HOLD) kısa olmalı.
TIME_LIMIT_SECONDS = 90.0


class SummaryFailedError(Exception):
    """Özet çıkmadı ya da kullanılamaz: yarıda kesildi, boş geldi ya da bölümün çoğunu atladı."""


class SummarizeConversation:
    def __init__(
        self,
        catalog: Catalog,
        gateway: ModelGateway,
        events: TryEvents,
        keys: KeyChooser,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._catalog = catalog
        self._gateway = gateway
        self._events = events
        self._keys = keys
        self._clock = clock

    async def __call__(self, model_id: uuid.UUID, messages: Sequence[ChatMessage]) -> str | None:
        """model_id sohbetin son cevabını yazan modeldir. Özellik kapalıysa None döner."""
        model = await self._summarizer(model_id)
        if model is None:
            return None
        price = price_at(model.prices, self._clock())
        route = await self._keys.first(model)
        if price is None or route is None:
            raise RoutingUnavailableError
        attempt = ModelTry(
            uuid.uuid4(), model.id, model.reasoning_effort, price, key_id=route.key_id
        )
        # İstek ücretli. Servis istek sürerken çökerse harcamanın izi bu olayda kalır.
        await self._events.start(attempt)
        started = time.monotonic()
        summary = ""
        try:
            async with asyncio.timeout(TIME_LIMIT_SECONDS):
                summary, finished = await self._ask(model, route, messages)
            attempt = replace(
                attempt, error=None, finish_reason=finished.reason, usage=finished.usage
            )
        except TimeoutError:
            attempt = replace(attempt, error="timeout")
        except ProviderError as failure:
            await self._keys.failed(route, failure)
            attempt = replace(
                attempt, error=try_error(failure.reason), may_be_billed=failure.may_be_billed
            )
        latency_ms = round((time.monotonic() - started) * 1000)
        await self._events.finish(replace(attempt, latency_ms=latency_ms))
        # Yarım özet, kesildiği yerden sonraki her şeyi sessizce unuttururdu.
        # Bölümün çoğunu atlayan özet de öyle.
        is_short = is_too_short(summary, messages)
        if attempt.finish_reason != "stop" or not summary or is_short:
            extra = {
                "model_id": str(model.id),
                "error": attempt.error,
                "finish_reason": attempt.finish_reason,
                "is_too_short": is_short,
            }
            logger.warning("summary.failed", extra=extra)
            raise SummaryFailedError
        return summary

    async def _summarizer(self, model_id: uuid.UUID) -> CatalogModel | None:
        """Kuraldaki model. Sohbetin modeli başka bir firmanınsa o modelin kendisi."""
        rule = await self._catalog.rule(SUMMARY_RULE)
        if rule is None:
            return None
        answering = await self._catalog.model(model_id)
        if answering is None or answering.kind != "text":
            raise UnknownModelError
        model = rule.primary if rule.primary.provider == answering.provider else answering
        # Kapatılmış modele yeni istek gitmez.
        return model if is_selectable(model) else None

    async def _ask(
        self, model: CatalogModel, route: KeyRoute, messages: Sequence[ChatMessage]
    ) -> tuple[str, Finished]:
        parts = self._gateway.stream(
            route.gateway_model_name,
            INSTRUCTIONS,
            [ChatMessage("user", question(messages))],
            min(MAX_OUTPUT_TOKENS, model.max_output_tokens or MAX_OUTPUT_TOKENS),
            model.reasoning_effort,
        )
        texts: list[str] = []
        async with aclosing(parts):
            async for part in parts:
                if isinstance(part, TextChunk):
                    texts.append(part.text)
                elif isinstance(part, Finished):
                    return "".join(texts).strip(), part
        # Geçit yarıda kalan cevapta kendisi hata verir, buraya gelinmez.
        raise ProviderError("unfinished", "interrupted")
