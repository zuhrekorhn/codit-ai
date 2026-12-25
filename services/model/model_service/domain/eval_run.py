"""Soru setinin bir modele sorulması: çalıştırma, sonuçları ve harcama sınırı."""

import uuid
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from model_service.domain.pricing import TokenPrice
from model_service.domain.selection import ReasoningEffort

# Aylık sınırın ayı Türkiye saatine göre başlar.
BUDGET_TIMEZONE = ZoneInfo("Europe/Istanbul")

type RunStatus = Literal["queued", "running", "completed", "budget_reached", "cancelled", "failed"]
type AnswerStatus = Literal["asking", "answered", "failed"]
type Outcome = Literal["correct", "wrong", "unknown", "review"]
type Scoring = Literal["rules", "number", "choice", "fact", "blind"]
READ_MARGIN = 12
ACTIVE: tuple[RunStatus, ...] = ("queued", "running")

# Süreç cevap gelmeden ölürse sorunun hata kodu.
INTERRUPTED = "interrupted"
MAX_ATTEMPTS = 2
# Düşünme de bu sınırdan düşer. Kısa olsaydı düşünen modelin cevabı boş kalabilirdi.
MAX_OUTPUT_TOKENS = 16_000
# Yeniden sorulunca düzelebilecek hatalar. Reddedilen istek yine reddedilir.
_RETRYABLE = frozenset({INTERRUPTED, "rate_limited", "timeout", "provider_error"})


class EvalRunNotFoundError(Exception):
    """Bu kimlikle çalıştırma yok."""


class EvalSetChangedError(Exception):
    """Setin dosyası sınavdan sonra değişmiş. Cevaplar yanlış sorunun yanında görünebilirdi."""


class EvalBudgetExceededError(Exception):
    """Soru setinin aylık harcama sınırı bu çalıştırmaya yetmiyor."""


class IdempotencyKeyReusedError(Exception):
    """Anahtar daha önce başka bir istekte kullanılmış."""


@dataclass(frozen=True)
class EvalSet:
    name: str
    # Soru dosyasının özeti. Çalıştırma sırasında dosya değişirse anlaşılır.
    digest: str
    questions: tuple[Mapping[str, Any], ...]
    # Adayın kazanması için okunan sorularda gereken fark. Soru sayısı farklı set kendisi söyler.
    read_margin: int = READ_MARGIN

    @property
    def blind_count(self) -> int:
        return sum(question["scoring"] == "blind" for question in self.questions)

    @property
    def task_types(self) -> list[str]:
        return sorted({question["task_type"] for question in self.questions})

    @property
    def fact_ids(self) -> set[str]:
        """Yanlış cevabı uydurma sayılan bilgi soruları."""
        return {question["id"] for question in self.questions if question["scoring"] == "fact"}


@dataclass(frozen=True)
class RunRequest:
    """İsteğin anahtarı ve özeti. Aynı istek ikinci kez gelirse ikinci sınav başlamaz."""

    key: uuid.UUID
    request_hash: str


@dataclass(frozen=True)
class NewRun:
    """Başlatılacak sınav. Koşullar istek geldiği andaki halleriyle saklanır."""

    eval_set: str
    set_digest: str
    question_count: int
    model_id: uuid.UUID
    gateway_model_name: str
    price_id: uuid.UUID
    reasoning_effort: str | None
    system_prompt_version: int
    max_cost: int


@dataclass(frozen=True)
class EvalCounts:
    asking: int
    correct: int
    wrong: int
    unknown: int
    review: int
    blind: int
    failed: int


@dataclass(frozen=True)
class EvalRun:
    id: uuid.UUID
    eval_set: str
    set_digest: str
    model_id: uuid.UUID
    reasoning_effort: str | None
    system_prompt_version: int
    status: RunStatus
    max_cost: int
    cost: int
    question_count: int
    counts: EvalCounts
    wrong_ids: frozenset[str]
    median_first_text_ms: int | None
    created_by: uuid.UUID
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None

    @property
    def is_complete(self) -> bool:
        """Bütün sorular cevaplandı mı? Eksik sınavdan karar çıkmaz."""
        return self.status == "completed" and self.counts.failed == 0


@dataclass(frozen=True)
class EvalScored:
    """Setin dosyasına bakılarak bulunan sayılar."""

    question_count: int
    invented: int


@dataclass(frozen=True)
class EvalAnswer:
    question_id: str
    status: AnswerStatus
    answer: str | None
    outcome: Outcome | None
    error_code: str | None
    first_text_ms: int | None
    total_ms: int | None
    input_tokens: int | None
    output_tokens: int | None
    reasoning_tokens: int | None
    cost: int


@dataclass(frozen=True)
class AskedModel:
    """Anahtarı seçilecek model (application/choose_key.py)."""

    id: uuid.UUID
    provider: str
    gateway_model_name: str


@dataclass(frozen=True)
class EvalJob:
    """Worker'ın yürüteceği sınav, başladığı andaki koşullarıyla."""

    id: uuid.UUID
    eval_set: str
    set_digest: str
    model_id: uuid.UUID
    provider: str
    gateway_model_name: str
    reasoning_effort: ReasoningEffort | None
    prompt: str
    price: TokenPrice
    # Modelin verebileceği en uzun cevap, token.
    longest_answer: int
    max_cost: int
    # Durdurulmuş sınav yalnızca yarım kalan soruları kapatmak için açılır.
    running: bool

    @property
    def model(self) -> AskedModel:
        return AskedModel(self.model_id, self.provider, self.gateway_model_name)


@dataclass(frozen=True)
class AskedQuestion:
    status: AnswerStatus
    error_code: str | None
    attempts: int
    cost: int


def longest_output(longest_answer: int) -> int:
    """Bir sorunun en uzun cevabı, token. longest_answer modelin kendi sınırıdır."""
    return min(MAX_OUTPUT_TOKENS, longest_answer)


def is_waiting(asked: AskedQuestion | None) -> bool:
    """Soru hiç sorulmadı mı ya da geçici bir hatadan sonra bir hakkı daha var mı?"""
    if asked is None:
        return True
    return (
        asked.status == "failed"
        and asked.attempts < MAX_ATTEMPTS
        and asked.error_code in _RETRYABLE
    )


@dataclass(frozen=True)
class EvalLimits:
    """Sunucu ayarındaki sınırlar, USD mikro-cent."""

    run: int
    monthly: int


@dataclass(frozen=True)
class EvalSpending:
    """Bu ayın harcaması ve süren sınavların henüz harcanmamış payı."""

    spent: int
    reserved: int


def check_budget(spending: EvalSpending, max_cost: int, monthly_limit: int | None) -> None:
    """monthly_limit None ise sınav sahte modelle yapılır, gerçek para harcamaz."""
    if monthly_limit is None:
        return
    if spending.spent + spending.reserved + max_cost > monthly_limit:
        raise EvalBudgetExceededError


def month_start(now: datetime) -> datetime:
    local = now.astimezone(BUDGET_TIMEZONE)
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def asked_set(run: EvalRun, sets: Collection[EvalSet]) -> EvalSet | None:
    """Sınavda sorulan set. Dosyası sonradan değiştiyse ya da silindiyse None."""
    found = find_set(sets, run.eval_set)
    return found if found is not None and found.digest == run.set_digest else None


def scored(run: EvalRun, sets: Collection[EvalSet]) -> EvalScored | None:
    asked = asked_set(run, sets)
    if asked is None:
        return None
    return EvalScored(len(asked.questions) - asked.blind_count, len(run.wrong_ids & asked.fact_ids))


def find_set(sets: Collection[EvalSet], name: str) -> EvalSet | None:
    return next((item for item in sets if item.name == name), None)
