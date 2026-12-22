"""Sınavın tahmini tutarı. Tutarlar USD mikro-cent."""

from collections.abc import Collection
from dataclasses import dataclass
from typing import Literal

from model_service.domain.eval_run import EvalAnswer, EvalSet, longest_output
from model_service.domain.eval_scoring import prompt_for
from model_service.domain.pricing import (
    TokenPrice,
    estimate_input_tokens,
    token_cost,
    worst_case_cost,
)
from model_service.domain.usage import TokenUsage, usage_cost

type Basis = Literal["previous_run", "rough"]

# Az düşünen modellerin önceki sınavlardaki cevapları ortalama 110-250 token tuttu.
SHORT_OUTPUT_TOKENS = 300
# Ayar gönderilmezse model kendi varsayılanıyla düşünür, bu yüzden o da uzun sayılır.
LONG_OUTPUT_TOKENS = 1_000
_SHORT_EFFORTS = frozenset({"none", "low"})

# Önerilen sınırın payı. Kaba tahmin daha çok yanılır.
_MARGIN_PERCENT: dict[Basis, int] = {"previous_run": 125, "rough": 200}


@dataclass(frozen=True)
class EvalEstimate:
    basis: Basis
    cost: int
    suggested_max_cost: int


def estimate(
    eval_set: EvalSet,
    price: TokenPrice,
    reasoning_effort: str | None,
    longest_answer: int,
    previous: Collection[EvalAnswer],
) -> EvalEstimate:
    """previous, aynı koşullardaki son bitmiş sınavın cevaplarıdır. Yoksa boştur."""
    inputs = [estimate_input_tokens([prompt_for(question)]) for question in eval_set.questions]
    known = _known_cost(len(inputs), price, previous)
    basis: Basis = "rough" if known is None else "previous_run"
    cost = _rough_cost(inputs, price, reasoning_effort) if known is None else known
    # Tek soruya bile en pahalı hali kadar yer ayrılır. Pay eklenmezse son sorular sorulamazdı.
    worst = worst_case_cost(max(inputs), longest_output(longest_answer), [price])
    return EvalEstimate(basis, cost, max(1, cost * _MARGIN_PERCENT[basis] // 100 + worst))


def _known_cost(count: int, price: TokenPrice, previous: Collection[EvalAnswer]) -> int | None:
    costs = [
        usage_cost(TokenUsage(answer.input_tokens, answer.output_tokens), price)
        for answer in previous
        if answer.input_tokens is not None and answer.output_tokens is not None
    ]
    # Token sayısı bilinmeyen sorular ortalama kadar tutmuş sayılır.
    return sum(costs) * count // len(costs) if costs else None


def _rough_cost(inputs: list[int], price: TokenPrice, reasoning_effort: str | None) -> int:
    output = SHORT_OUTPUT_TOKENS if reasoning_effort in _SHORT_EFFORTS else LONG_OUTPUT_TOKENS
    total = 0
    for tokens in inputs:
        at = price.for_input(tokens)
        total += token_cost((tokens, at.input_per_mtok), (output, at.output_per_mtok))
    return total
