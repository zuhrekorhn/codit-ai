"""Soru setlerini klasörden okuyan adaptör (adapters/eval_sets.py)."""

import json
from pathlib import Path

from model_service.adapters.eval_sets import FileEvalSets

EVALS = Path(__file__).parents[1] / "evals"


def _write(folder: Path, name: str, questions: list[dict[str, str]] | None) -> None:
    folder.mkdir(parents=True)
    (folder / "set.json").write_text(json.dumps({"name": name}), encoding="utf-8")
    if questions is None:
        return
    lines = "".join(json.dumps(question) + "\n" for question in questions)
    (folder / "questions.jsonl").write_text(lines, encoding="utf-8")


def test_sorusu_olmayan_set_sinavlara_girmez(tmp_path: Path) -> None:
    """İçerik denetimi gibi setler de aynı klasörde duruyor, onlar modele sorulmuyor."""
    _write(tmp_path / "sorulu-v1", "sorulu-v1", [{"id": "s1", "prompt": "iki kere iki"}])
    _write(tmp_path / "sorusuz-v1", "sorusuz-v1", None)

    found = FileEvalSets(tmp_path).all()

    assert [eval_set.name for eval_set in found] == ["sorulu-v1"]
    assert len(found[0].questions) == 1


def test_repodaki_setlerden_yalnizca_sinav_setleri_okunur() -> None:
    names = [eval_set.name for eval_set in FileEvalSets(EVALS).all()]

    assert "tr-general-v1" in names
    assert "moderation-v1" not in names
