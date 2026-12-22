"""scripts/eval_score.py betiğinin testleri: okuma kararları.

Kazanma kuralının testleri services/model/tests/test_eval_decision.py dosyasında.
"""

import json
from pathlib import Path

import eval_score as script


def test_set_kendi_okuma_farkini_soyleyebilir() -> None:
    assert script.read_margin("tr-general-v1") == 12
    assert script.read_margin("tr-tasks-v1") == 13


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
