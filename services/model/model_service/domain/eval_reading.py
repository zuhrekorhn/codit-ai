"""İki sınavın cevaplarının model adı gizliyken okunması.

Bugünkü seçenek baseline, onun yerine geçmesi düşünülen aday challenger'dır. Okuyan yalnızca
solu ve sağı görür.
"""

import hashlib
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from model_service.domain.eval_run import EvalAnswer, EvalRun
from model_service.domain.eval_scoring import prompt_for

type Decision = Literal["left", "right", "equal", "correct", "wrong", "unknown"]
type Choice = Literal["baseline", "challenger", "equal"]
type Verdict = Literal["correct", "wrong", "unknown"]
type Answers = Mapping[str, EvalAnswer]


class EvalReadingNotFoundError(Exception):
    """Bu kimlikle okuma ya da okumada bu kimlikle cevap yok."""


class EvalRunIncompleteError(Exception):
    """Sınav bitmemiş ya da cevapsız sorusu var. Okunsa da karar çıkmazdı."""


class EvalReadingReversedError(Exception):
    """Aynı iki sınavın okuması ters rollerle açılmış."""


class EvalReadingFinishedError(Exception):
    """Okuma bitmiş. Sonuç görüldükten sonra karar değişemez."""


class EvalReadingUnfinishedError(Exception):
    """Kararı verilmemiş cevap var."""


@dataclass(frozen=True)
class JudgedAnswer:
    """Kuralın karar veremediği cevaba insanın verdiği karar ve verildiği okuma."""

    verdict: Verdict
    reading_id: uuid.UUID
    # Okuma bitti mi? Bitmeden puan sonuca girmez, yoksa okuyan ara sonucu görürdü.
    is_final: bool


type Judged = Mapping[tuple[uuid.UUID, str], JudgedAnswer]


@dataclass(frozen=True)
class EvalReading:
    id: uuid.UUID
    baseline_run_id: uuid.UUID
    challenger_run_id: uuid.UUID
    created_at: datetime
    finished_at: datetime | None
    # Okunarak puanlanan soruların kararları.
    choices: Mapping[str, Choice]
    # İki sınavın elle puanlanmış cevapları, sınav ve soru kimliğine göre.
    judged: Judged

    def challenger_is_left(self, question_id: str) -> bool:
        """Karışık görünür ama aynı soru için hep aynıdır."""
        digest = hashlib.sha256(f"{self.id}|{question_id}".encode()).digest()
        return digest[0] % 2 == 1

    def sides(self, question_id: str) -> tuple[uuid.UUID, uuid.UUID]:
        """Soldaki ve sağdaki sınav."""
        pair = (self.baseline_run_id, self.challenger_run_id)
        return pair[::-1] if self.challenger_is_left(question_id) else pair


@dataclass(frozen=True)
class ChoiceMade:
    question_id: str
    choice: Choice


@dataclass(frozen=True)
class AnswerJudged:
    run_id: uuid.UUID
    question_id: str
    verdict: Verdict


@dataclass(frozen=True)
class ReadingItem:
    id: str
    kind: Literal["pair", "fact"]
    prompt: str
    expected: tuple[str, ...]
    left: str
    right: str | None
    decision: Decision | None


def check_complete(run: EvalRun) -> None:
    if not run.is_complete:
        raise EvalRunIncompleteError


def reading_items(
    reading: EvalReading,
    questions: Sequence[Mapping[str, Any]],
    answers: Mapping[uuid.UUID, Answers],
) -> list[ReadingItem]:
    """Önce yan yana okunacak cevaplar, sonra kuralın karar veremediği bilgi cevapları."""
    blind = [question for question in questions if question["scoring"] == "blind"]
    rest = [question for question in questions if question["scoring"] != "blind"]
    pairs = [_pair(reading, question, answers) for question in blind]
    return pairs + [item for question in rest for item in _facts(reading, question, answers)]


def _pair(
    reading: EvalReading, question: Mapping[str, Any], answers: Mapping[uuid.UUID, Answers]
) -> ReadingItem:
    number = question["id"]
    left, right = (answers[run_id][number].answer or "" for run_id in reading.sides(number))
    decision = _shown(reading, number)
    return ReadingItem(f"pair:{number}", "pair", prompt_for(question), (), left, right, decision)


def _shown(reading: EvalReading, question_id: str) -> Decision | None:
    choice = reading.choices.get(question_id)
    if choice is None or choice == "equal":
        return choice
    is_left = (choice == "challenger") == reading.challenger_is_left(question_id)
    return "left" if is_left else "right"


def _facts(
    reading: EvalReading, question: Mapping[str, Any], answers: Mapping[uuid.UUID, Answers]
) -> list[ReadingItem]:
    number = question["id"]
    items = []
    for side, run_id in zip(("left", "right"), reading.sides(number), strict=True):
        answer = answers[run_id][number]
        judged = reading.judged.get((run_id, number))
        # Başka bir okumada puanlanan cevap yeniden sorulmaz.
        if answer.outcome != "review" or (judged and judged.reading_id != reading.id):
            continue
        items.append(
            ReadingItem(
                f"{side}:{number}",
                "fact",
                prompt_for(question),
                tuple(question["answers"]),
                answer.answer or "",
                None,
                judged.verdict if judged else None,
            )
        )
    return items


def decided(
    reading: EvalReading, item: ReadingItem, decision: Decision
) -> ChoiceMade | AnswerJudged:
    """Kararın hangi sınava ait olduğu. Karar cevabın türüne uymuyorsa ValueError."""
    side, _, number = item.id.partition(":")
    left, right = reading.sides(number)
    if item.kind == "fact" and decision in ("correct", "wrong", "unknown"):
        return AnswerJudged(left if side == "left" else right, number, decision)
    if item.kind == "pair" and decision == "equal":
        return ChoiceMade(number, "equal")
    if item.kind == "pair" and decision in ("left", "right"):
        chosen = left if decision == "left" else right
        is_challenger = chosen == reading.challenger_run_id
        return ChoiceMade(number, "challenger" if is_challenger else "baseline")
    raise ValueError(decision)
