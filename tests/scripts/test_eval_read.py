"""scripts/eval_read.py betiğinin testleri: okuma sayfası model adını göstermemeli."""

import json
from pathlib import Path
from typing import Any

import eval_read as script
import pytest
from eval_score import load_readings, second_is_left

PAIR = ("gpt-ucuz_none", "gpt-pahali_low")
QUESTIONS: list[dict[str, Any]] = [
    {"id": "own-1", "scoring": "blind", "prompt": "E-posta yaz"},
    {"id": "own-2", "scoring": "blind", "prompt": "Özetle"},
    {"id": "simpleqa-1", "scoring": "fact", "prompt": "Hangi bölüm?", "answers": ["7"]},
    {"id": "gsm8k-1", "scoring": "number", "prompt": "Kaç?", "answers": ["5"]},
]


def _answers(text: str) -> dict[str, dict[str, Any]]:
    return {
        "own-1": {"answer": f"{text} e-posta"},
        "own-2": {"answer": f"{text} özet"},
        "simpleqa-1": {"answer": "7. bölüm"},
        "gsm8k-1": {"answer": "Cevap: 5"},
    }


def _items(readings_path: Path) -> list[dict[str, Any]]:
    answers = [_answers("birinci"), _answers("ikinci")]
    items: list[dict[str, Any]] = script.reading_items(
        PAIR, QUESTIONS, answers, load_readings(readings_path)
    )
    return items


def test_sayfaya_giden_veride_model_adi_yok(tmp_path: Path) -> None:
    page = json.dumps(_items(tmp_path / "readings.json"), ensure_ascii=False)

    assert "ucuz" not in page
    assert "pahali" not in page


def test_cevaplar_soruya_gore_yer_degistirir(tmp_path: Path) -> None:
    pairs = [item for item in _items(tmp_path / "readings.json") if item["kind"] == "pair"]

    assert {item["id"] for item in pairs} == {"own-1", "own-2"}
    for item in pairs:
        left = "ikinci" if second_is_left(PAIR, item["id"]) else "birinci"
        assert item["left"].startswith(left)


def test_belirsiz_bilgi_cevabi_iki_sinav_icin_de_sorulur(tmp_path: Path) -> None:
    facts = [item for item in _items(tmp_path / "readings.json") if item["kind"] == "fact"]

    assert len(facts) == 2
    assert all(item["expected"] == "7" for item in facts)


def test_karar_kaydedilir_ve_soru_bir_daha_gelmez(tmp_path: Path) -> None:
    path = tmp_path / "readings.json"

    script.save_decision(path, PAIR, {"kind": "pair", "id": "own-1", "decision": "left"})
    script.save_decision(path, PAIR, {"kind": "fact", "id": "1:simpleqa-1", "decision": "wrong"})

    readings = load_readings(path)
    assert readings.pairs == {"gpt-ucuz_none__gpt-pahali_low": {"own-1": "left"}}
    assert readings.facts == {"gpt-pahali_low": {"simpleqa-1": "wrong"}}
    assert {item["id"] for item in _items(path)} == {"own-2", "0:simpleqa-1"}


@pytest.mark.parametrize(
    "decision",
    [
        {"kind": "pair", "id": "own-1", "decision": "correct"},
        {"kind": "fact", "id": "1:simpleqa-1", "decision": "left"},
        {"kind": "baska", "id": "own-1", "decision": "left"},
    ],
)
def test_taninmayan_karar_kaydedilmez(tmp_path: Path, decision: dict[str, str]) -> None:
    path = tmp_path / "readings.json"

    with pytest.raises(ValueError, match="karar"):
        script.save_decision(path, PAIR, decision)

    assert not path.exists()


def test_cevabi_eksik_soru_okumaya_gelmez(tmp_path: Path) -> None:
    answers = [_answers("birinci"), {}]

    items = script.reading_items(PAIR, QUESTIONS, answers, load_readings(tmp_path / "yok.json"))

    assert {item["kind"] for item in items} == {"fact"}
