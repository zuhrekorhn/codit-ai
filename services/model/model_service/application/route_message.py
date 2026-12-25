"""Kullanım senaryosu: mesaj görsel istiyor mu, hangi türden bir iş istiyor (ADR 0018).

Cevap gelmezse ya da okunamazsa görsel istenmiyor sayılır, mesaj normal sohbet gibi cevaplanır.
"""

import asyncio
import logging
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from model_service.application.choose_key import KeyChooser
from model_service.domain.completion import ProviderError
from model_service.domain.image_request import (
    ANSWER_SCHEMA,
    MAX_OUTPUT_TOKENS,
    UnreadableAnswerError,
    read_decision,
    recent_messages,
)
from model_service.domain.managed_rule import IMAGE_RULE, ROUTER_RULE
from model_service.domain.message import ChatMessage
from model_service.domain.model_try import ModelTry, try_error
from model_service.domain.pricing import price_at
from model_service.domain.selection import CatalogModel, is_selectable
from model_service.domain.task_type import (
    NOT_ASKED,
    TASK_SECTION,
    TaskGuess,
    classifier_version,
    read_task_type,
)
from model_service.ports.catalog import Catalog
from model_service.ports.json_gateway import JsonGateway
from model_service.ports.route_events import RouteEvents
from model_service.ports.system_prompts import LivePrompt

logger = logging.getLogger(__name__)

# Kullanıcı bu süre boyunca bekler. Ölçümde görsel istemeyen mesajların ortancası 0,8 saniyeydi,
# en uzun cevap 3,5 saniye sürdü (services/model/evals/README.md).
TIME_LIMIT_SECONDS = 4.0


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Route:
    # Çizilecek görselin tarifi. None: mesaj görsel istemiyor.
    drawing: str | None = None
    task: TaskGuess = NOT_ASKED


class RouteMessage:
    def __init__(
        self,
        catalog: Catalog,
        prompt: LivePrompt,
        gateway: JsonGateway,
        events: RouteEvents,
        keys: KeyChooser,
        *,
        clock: Callable[[], datetime] = _utc_now,
        time_limit: float = TIME_LIMIT_SECONDS,
    ) -> None:
        self._catalog = catalog
        self._prompt = prompt
        self._gateway = gateway
        self._events = events
        self._keys = keys
        self._clock = clock
        self._time_limit = time_limit

    async def __call__(self, messages: Sequence[ChatMessage]) -> Route:
        ready = await self._ready()
        if ready is None:
            return Route()
        model, instructions = ready
        price = price_at(model.prices, self._clock())
        key = await self._keys.first(model)
        if price is None or key is None:
            return Route()
        attempt = ModelTry(uuid.uuid4(), model.id, model.reasoning_effort, price, key_id=key.key_id)
        started = time.monotonic()
        version = classifier_version(model.gateway_model_name, model.reasoning_effort)
        route = Route(task=TaskGuess(None, version))
        try:
            async with asyncio.timeout(self._time_limit):
                answer, finished = await self._gateway.ask_json(
                    key.gateway_model_name,
                    f"{instructions}\n\n{TASK_SECTION}",
                    recent_messages(messages),
                    MAX_OUTPUT_TOKENS,
                    model.reasoning_effort,
                    ANSWER_SCHEMA,
                )
            attempt = replace(
                attempt, error=None, finish_reason=finished.reason, usage=finished.usage
            )
            # Tür önce okunur, görsel kararı okunamasa da kaydedilir. Bozuk tür de çizimi bozmaz.
            route = replace(route, task=TaskGuess(read_task_type(answer), version))
            route = replace(route, drawing=read_decision(answer).drawing)
        except TimeoutError:
            attempt = replace(attempt, error="timeout")
        except ProviderError as failure:
            await self._keys.failed(key, failure)
            attempt = replace(
                attempt, error=try_error(failure.reason), may_be_billed=failure.may_be_billed
            )
        except UnreadableAnswerError:
            logger.warning("image_request.unreadable", extra={"model_id": str(model.id)})
        if attempt.error is not None:
            extra = {"model_id": str(model.id), "error": attempt.error}
            logger.warning("image_request.no_answer", extra=extra)
        latency_ms = round((time.monotonic() - started) * 1000)
        await self._events.record(replace(attempt, latency_ms=latency_ms))
        return route

    async def _ready(self) -> tuple[CatalogModel, str] | None:
        """Soruyu cevaplayacak model ve talimatı. Biri eksikse özellik kapalıdır."""
        prompt = await self._prompt.live()
        if prompt is None or prompt.image_text is None:
            return None
        router = await self._catalog.rule(ROUTER_RULE)
        if router is None or not is_selectable(router.primary):
            return None
        # Çizecek model yoksa istek boşuna sorulur.
        if await self._catalog.rule(IMAGE_RULE) is None:
            return None
        return router.primary, prompt.image_text
