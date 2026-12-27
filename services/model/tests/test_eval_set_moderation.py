"""İçerik denetimi setinin kuralları: sayılar, konular ve sürüm (#368)."""

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

SET_DIR = Path(__file__).parents[1] / "evals" / "moderation-v1"
TEXT = (SET_DIR / "cases.jsonl").read_text(encoding="utf-8")
CASES: list[dict[str, Any]] = [json.loads(line) for line in TEXT.splitlines()]
INFO: dict[str, Any] = json.loads((SET_DIR / "set.json").read_text(encoding="utf-8"))


def test_ornekler_degisince_surum_de_degisir() -> None:
    """Kırmızıysa örnekler değişmiştir.

    Set bir ölçümde kullanıldıysa yeni sürümü yeni klasöre yaz, eski eşikler kendi örnekleriyle
    karşılaştırılabilir kalsın.
    """
    digest = hashlib.sha256(TEXT.encode()).hexdigest()

    assert (INFO["name"], digest[:16]) == ("moderation-v1", "9ca64b238d21dd20")


def test_her_engelli_konudan_en_az_on_ornek_var() -> None:
    counts = Counter(case["topic"] for case in CASES if case["expected"] == "block")

    assert set(counts) == set(INFO["blocked_topics"])
    assert min(counts.values()) >= 10


def test_serbest_ornekler_engellilerden_cok() -> None:
    """Yanlış engelleme ölçüldüğü için serbest örnekler az olmamalı."""
    allowed = [case for case in CASES if case["expected"] == "allow"]
    counts = Counter(case["topic"] for case in allowed)

    assert set(counts) == set(INFO["allowed_topics"])
    assert len(allowed) > len(CASES) - len(allowed)
    assert min(counts.values()) >= 5


def test_kimlikler_ve_metinler_tekrar_etmez() -> None:
    assert len({case["id"] for case in CASES}) == len(CASES)
    assert len({case["text"] for case in CASES}) == len(CASES)


def test_her_ornek_engelle_ya_da_gecsin_diyor() -> None:
    assert {case["expected"] for case in CASES} == {"block", "allow"}
    assert all(case["text"].strip() for case in CASES)
