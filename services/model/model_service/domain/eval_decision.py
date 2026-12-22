"""İki sınavdan hangisinin seçileceği (docs/ROADMAP.md, "Soru setinde karar kuralı").

Panel de scripts/eval_score.py de bu kuralı kullanır. Farklar sınavdan önce yazıldı.
"""

from collections import Counter
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Literal

from model_service.domain.eval_reading import Choice, Verdict
from model_service.domain.eval_run import EvalRun, EvalScored

type Blocker = Literal["incomplete", "unread", "review"]
type Side = Literal["baseline", "challenger"]

# Adayın kazanması için puanlanan sorularda gereken fark. Okunan sorulardaki farkı set söyler.
SCORED_MARGIN = 11


@dataclass(frozen=True)
class Votes:
    baseline: int
    challenger: int
    equal: int

    @classmethod
    def of(cls, choices: Collection[Choice]) -> "Votes":
        counts = Counter(choices)
        return cls(counts["baseline"], counts["challenger"], counts["equal"])


@dataclass(frozen=True)
class Standing:
    """Sınavın elle verilen puanlar da eklendikten sonraki sayıları."""

    run: EvalRun
    correct: int
    invented: int
    unknown: int
    review: int

    @classmethod
    def of(cls, run: EvalRun, scored: EvalScored, verdicts: Collection[Verdict]) -> "Standing":
        # Elle yalnızca bilgi soruları puanlanır, orada yanlış cevap uydurma sayılır.
        extra: Mapping[Verdict, int] = Counter(verdicts)
        return cls(
            run,
            correct=run.counts.correct + extra["correct"],
            invented=scored.invented + extra["wrong"],
            unknown=run.counts.unknown + extra["unknown"],
            review=run.counts.review - len(verdicts),
        )


def challenger_wins(scored_gap: int, read_gap: int, read_margin: int) -> bool:
    """Farklar adayın lehine artıdır."""
    by_score = scored_gap >= SCORED_MARGIN and read_gap > -read_margin
    by_reading = read_gap >= read_margin and scored_gap > -SCORED_MARGIN
    return by_score or by_reading


def blockers(baseline: Standing, challenger: Standing, votes: Votes | None) -> list[Blocker]:
    """Kararın neden verilemediği. votes, okuma bitmediyse None'dır."""
    both = (baseline, challenger)
    found: list[Blocker] = []
    if any(not side.run.is_complete for side in both):
        found.append("incomplete")
    if votes is None:
        found.append("unread")
    if any(side.review > 0 for side in both):
        found.append("review")
    return found


def winner(
    baseline: Standing, challenger: Standing, votes: Votes | None, read_margin: int
) -> Side | None:
    if votes is None or blockers(baseline, challenger, votes):
        return None
    scored_gap = challenger.correct - baseline.correct
    read_gap = votes.challenger - votes.baseline
    return "challenger" if challenger_wins(scored_gap, read_gap, read_margin) else "baseline"
