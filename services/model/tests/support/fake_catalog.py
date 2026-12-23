"""Tahmin testlerinin bellek içi kataloğu ve örnek modelleri. Tutarların birimi USD mikro-cent."""

import dataclasses
import uuid
from datetime import UTC, datetime

from model_service.domain.pricing import TokenPrice
from model_service.domain.selection import CatalogModel, RoutingRule
from model_service.domain.system_prompt import SystemPrompt

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
PROMPT = SystemPrompt("v1", "Kısa yaz.", "Bugün {tarih}.")


def price(input_usd: int, output_usd: int, start: datetime = NOW) -> TokenPrice:
    return TokenPrice(input_usd * 100_000_000, output_usd * 100_000_000, None, None, start)


def text_model(*prices: TokenPrice, window: int = 100_000, max_output: int = 1_000) -> CatalogModel:
    return CatalogModel(
        id=uuid.uuid4(),
        provider="fake",
        kind="text",
        status="active",
        gateway_model_name="m",
        context_window=window,
        max_output_tokens=max_output,
        reasoning_effort=None,
        prices=prices,
    )


CHEAP = text_model(price(1, 2))  # 512 x 100 + 1.000 x 200 = 251.200
EXPENSIVE = text_model(price(3, 15))  # 512 x 300 + 1.000 x 1.500 = 1.653.600
INACTIVE = dataclasses.replace(CHEAP, id=uuid.uuid4(), status="inactive")
UNPRICED = dataclasses.replace(CHEAP, id=uuid.uuid4(), prices=())


class InMemoryCatalog:
    def __init__(self, *models: CatalogModel, **rules: RoutingRule) -> None:
        self._models = {model.id: model for model in models}
        self._rules = rules

    async def model(self, model_id: uuid.UUID) -> CatalogModel | None:
        return self._models.get(model_id)

    async def rule(self, task_type: str) -> RoutingRule | None:
        return self._rules.get(task_type)


class FixedPrompt:
    def __init__(self, prompt: SystemPrompt | None) -> None:
        self._prompt = prompt

    async def live(self) -> SystemPrompt | None:
        return self._prompt
