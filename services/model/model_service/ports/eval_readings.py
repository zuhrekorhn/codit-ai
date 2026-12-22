"""Kör okumaların kaydı. Gerçek hali adapters/eval_readings.py'de."""

import uuid
from collections.abc import Collection
from typing import Protocol

from model_service.domain.eval_reading import AnswerJudged, ChoiceMade, EvalReading, Judged
from model_service.domain.managed_model import Actor


class EvalReadings(Protocol):
    async def start(self, actor: Actor, baseline: uuid.UUID, challenger: uuid.UUID) -> EvalReading:
        """Okumayı açar. Aynı iki sınavın okuması varsa onu döner.

        O okumanın rolleri tersse EvalReadingReversedError fırlatır.
        """
        ...

    async def one(self, reading_id: uuid.UUID) -> EvalReading:
        """Yoksa EvalReadingNotFoundError fırlatır."""
        ...

    async def between(self, baseline: uuid.UUID, challenger: uuid.UUID) -> EvalReading | None:
        """İki sınavın okuması. Yoksa None, rolleri tersse EvalReadingReversedError."""
        ...

    async def judged(self, run_ids: Collection[uuid.UUID]) -> Judged:
        """Bu sınavların hangi okumada olursa olsun elle puanlanmış cevapları."""
        ...

    async def decide(
        self, actor: Actor, reading_id: uuid.UUID, decision: ChoiceMade | AnswerJudged
    ) -> None:
        """Kararı yazar ya da değiştirir. Okuma bittiyse EvalReadingFinishedError fırlatır."""
        ...

    async def finish(self, actor: Actor, reading_id: uuid.UUID, decision_count: int) -> None:
        """Okumayı kapatır. Bitmiş okuma değişmez ve denetim kaydı yazılmaz."""
        ...
