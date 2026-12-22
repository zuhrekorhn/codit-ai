"""scripts/eval_score.py betiğinin testleri: okuma kararları ve kazanma kuralı."""

import json
from pathlib import Path

import eval_score as script
import pytest


@pytest.mark.parametrize(
    ("scored", "read", "wins"),
    [
        (11, 0, True),
        (10, 11, False),
        (0, 12, True),
        (11, -11, True),
        (11, -12, False),
        (-11, 12, False),
        (-10, 12, True),
    ],
)
def test_pahali_secenek_yalnizca_yazili_farkla_kazanir(scored: int, read: int, wins: bool) -> None:
    assert script.expensive_wins(scored, read) is wins


def test_set_kendi_okuma_farkini_soyleyebilir() -> None:
    assert script.read_margin("tr-general-v1") == 12
    assert script.read_margin("tr-tasks-v1") == 13
    assert not script.expensive_wins(0, 12, 13)
    assert script.expensive_wins(0, 13, 13)


def test_okuma_kararlari_hangi_tarafta_oldugu_cozulerek_sayilir(tmp_path: Path) -> None:
    pair = ("ucuz_none", "pahali_low")
    ids = ["own-1", "own-2", "own-3"]
    left_is_second = {number: script.second_is_left(pair, number) for number in ids}
    votes = {
        "own-1": "left" if left_is_second["own-1"] else "right",
        "own-2": "right" if left_is_second["own-2"] else "left",
        "own-3": "equal",
    }
    path = tmp_path / "readings.json"
    path.write_text(json.dumps({"pairs": {"ucuz_none__pahali_low": votes}}), encoding="utf-8")

    readings = script.load_readings(path)

    assert script.count_votes(pair, readings.pairs["ucuz_none__pahali_low"]) == (1, 1, 1)


def test_taraflar_sorudan_soruya_degisir_ama_sabittir() -> None:
    pair = ("ucuz_none", "pahali_low")
    sides = [script.second_is_left(pair, f"own-{number}") for number in range(40)]

    assert 10 < sum(sides) < 30
    assert sides == [script.second_is_left(pair, f"own-{number}") for number in range(40)]
