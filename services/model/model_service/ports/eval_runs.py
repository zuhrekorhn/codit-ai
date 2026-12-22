"""Soru seti çalıştırmaları. Gerçek hali adapters/eval_runs.py'de."""

import uuid
from datetime import datetime
from typing import Protocol

from model_service.domain.eval_run import (
    EvalAnswer,
    EvalRun,
    EvalSet,
    EvalSpending,
    NewRun,
    RunRequest,
)
from model_service.domain.managed_model import Actor

# Sayfanın kaldığı yer: son satırın zamanı ve kimliği.
type RunPosition = tuple[datetime, uuid.UUID]


class EvalRuns(Protocol):
    async def start(
        self,
        actor: Actor,
        request: RunRequest,
        run: NewRun,
        *,
        since: datetime,
        monthly_limit: int | None,
    ) -> EvalRun:
        """Sınavı sıraya koyar. since, içinde bulunulan ayın başıdır.

        Aynı istek daha önce geldiyse o sınavı döner. Anahtar başka bir isteğe aitse
        IdempotencyKeyReusedError, aylık sınır yetmiyorsa EvalBudgetExceededError fırlatır.
        Denetimler ve kayıt aynı kilidin içindedir.
        """
        ...

    async def page(self, limit: int, before: RunPosition | None) -> list[EvalRun]:
        """En fazla limit sınav, yeniden eskiye."""
        ...

    async def one(self, run_id: uuid.UUID) -> EvalRun:
        """Yoksa EvalRunNotFoundError fırlatır."""
        ...

    async def answers(self, run_id: uuid.UUID) -> list[EvalAnswer]: ...

    async def last_answers(
        self, eval_set: EvalSet, model_id: uuid.UUID, reasoning_effort: str | None
    ) -> list[EvalAnswer]:
        """Aynı setin bu modelle ve ayarla bitmiş son sınavının cevapları. Yoksa boş."""
        ...

    async def cancel(self, actor: Actor, run_id: uuid.UUID) -> EvalRun:
        """Bitmemiş sınavı durdurur. Bitmiş sınav değişmez ve denetim kaydı yazılmaz."""
        ...

    async def spending(self, since: datetime) -> EvalSpending: ...
