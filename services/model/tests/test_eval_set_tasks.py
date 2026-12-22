"""Kodlama, çeviri ve özetleme setinin kuralları (#243)."""

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

SET_DIR = Path(__file__).parents[1] / "evals" / "tr-tasks-v1"
TEXT = (SET_DIR / "questions.jsonl").read_text(encoding="utf-8")
QUESTIONS: list[dict[str, Any]] = [json.loads(line) for line in TEXT.splitlines()]
INFO: dict[str, Any] = json.loads((SET_DIR / "set.json").read_text(encoding="utf-8"))


def test_sorular_degisince_surum_de_degisir() -> None:
    """Kırmızıysa sorular değişmiştir. Sınavda kullanılan setin yeni sürümü yeni klasöre yazılır."""
    digest = hashlib.sha256(TEXT.encode()).hexdigest()

    assert (INFO["name"], digest[:16]) == ("tr-tasks-v1", "8ee7c5fb221196a3")


def test_her_gorev_turunden_yirmi_soru_var() -> None:
    counts = Counter(question["task_type"] for question in QUESTIONS)

    assert counts == {"coding": 20, "translation": 20, "summarization": 20}
    assert set(counts) == set(INFO["task_types"])


def test_kimlikler_ve_sorular_tekrar_etmez() -> None:
    assert len({question["id"] for question in QUESTIONS}) == 60
    assert len({question["prompt"] for question in QUESTIONS}) == 60


def test_butun_sorular_okunarak_puanlanir_ve_kaynagi_yazili() -> None:
    assert {question["scoring"] for question in QUESTIONS} == {"blind"}
    assert {question["source"] for question in QUESTIONS} == set(INFO["sources"])


def test_tur_tahmini_seti_degismez_ve_turleri_esittir() -> None:
    """Ölçülen sonuç bu mesajlara aittir. Değişecekse yeni sürümü yeni dosyaya yazılır."""
    text = (SET_DIR.parent / "task-types-v1.jsonl").read_text(encoding="utf-8")
    rows = [json.loads(line) for line in text.splitlines()]

    assert hashlib.sha256(text.encode()).hexdigest()[:16] == "d23a6aca8f24bb06"
    assert len({row["id"] for row in rows}) == 240
    assert set(Counter(row["task_type"] for row in rows).values()) == {30}
