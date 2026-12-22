"""Soru setleri. Gerçek hali adapters/eval_sets.py'de."""

from collections.abc import Sequence
from typing import Protocol

from model_service.domain.eval_run import EvalSet


class EvalSets(Protocol):
    def all(self) -> Sequence[EvalSet]:
        """Bütün setler, ada göre sıralı."""
        ...
