"""Soru setlerini services/model/evals klasöründen okur (ports/eval_sets.py)."""

import hashlib
import json
from collections.abc import Sequence
from functools import cached_property
from pathlib import Path

from model_service.domain.eval_run import READ_MARGIN, EvalSet


class FileEvalSets:
    """Dosyalar ilk istekte okunur ve bellekte kalır. İmajda oldukları için değişmezler."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def all(self) -> Sequence[EvalSet]:
        return self._sets

    @cached_property
    def _sets(self) -> tuple[EvalSet, ...]:
        """Yalnızca modele sorulan setler. Klasörde başka setler de var (ör. moderation-v1)."""
        return tuple(_read(path.parent) for path in sorted(self._folder.glob("*/questions.jsonl")))


def _read(folder: Path) -> EvalSet:
    # Satır sonu sistemden sisteme değişmesin diye özet metinden hesaplanır.
    text = (folder / "questions.jsonl").read_text(encoding="utf-8")
    questions = tuple(json.loads(line) for line in text.splitlines())
    info = json.loads((folder / "set.json").read_text(encoding="utf-8"))
    digest = hashlib.sha256(text.encode()).hexdigest()
    return EvalSet(folder.name, digest, questions, info.get("read_margin", READ_MARGIN))
