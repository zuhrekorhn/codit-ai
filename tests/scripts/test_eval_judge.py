"""scripts/eval_judge.py betiğinin testleri: hakeme giden sorular ve kararların okunması."""

import eval_judge as script
import pytest
from eval_score import second_is_left

PAIR = ("ucuz", "pahali")


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Birincisi doğru.\nKarar: 1", "1"),
        ("**Karar: 2**", "2"),
        ("Karar: **eşit**", "eşit"),
        ("Karar: 1 demiştim.\nKarar: 2", "2"),
        ("İkisi de iyi.", None),
    ],
)
def test_hakemin_son_karari_okunur(answer: str, expected: str | None) -> None:
    assert script.verdict(answer) == expected


def test_hakem_iki_sirada_ayni_cevabi_secmezse_esit_sayilir() -> None:
    lines = {
        "a:12": "Karar: 1",
        "a:21": "Karar: 2",
        "b:12": "Karar: 2",
        "b:21": "Karar: 1",
        "c:12": "Karar: 1",
        "c:21": "Karar: 1",
        "d:12": "Karar: 1",
        "d:21": "Karar: eşit",
        "e:12": "Karar: 1",
        "f:12": "Karar: 1",
        "f:21": "Bilemedim",
    }

    assert script.judged(lines) == {"a": "first", "b": "second", "c": "equal", "d": "equal"}


def test_hakem_her_cifti_iki_sirayla_ve_model_adi_olmadan_gorur() -> None:
    questions = [
        {"id": "a", "scoring": "blind", "prompt": "Çevir", "source": "own"},
        {"id": "b", "scoring": "number", "prompt": "Topla", "source": "own"},
        {"id": "c", "scoring": "blind", "prompt": "Özetle", "source": "own"},
    ]
    answers = [{"a": {"answer": "İLK"}, "b": {"answer": "1"}}, {"a": {"answer": "SON"}}]

    asked = script.judge_questions(questions, answers)

    assert [item["id"] for item in asked] == ["a:12", "a:21"]
    assert asked[0]["prompt"].index("İLK") < asked[0]["prompt"].index("SON")
    assert asked[1]["prompt"].index("SON") < asked[1]["prompt"].index("İLK")
    assert all(name not in item["prompt"] for item in asked for name in PAIR)


def test_okuyanin_sol_ve_sag_kararlari_sinavlara_cevrilir() -> None:
    left = "second" if second_is_left(PAIR, "a") else "first"
    right = "first" if left == "second" else "second"

    assert script.human_votes(PAIR, {"a": "left"}) == {"a": left}
    assert script.human_votes(PAIR, {"a": "right"}) == {"a": right}
    assert script.human_votes(PAIR, {"a": "equal"}) == {"a": "equal"}


def test_rapor_okuyanla_uyumu_ve_okunamayan_karari_yazar() -> None:
    judge = {"a": "first", "b": "second", "c": "equal"}
    human = {"a": "first", "b": "first", "c": "second"}

    text = script.report(PAIR, judge, human, 4)

    assert "ucuz 1, pahali 1, eşit 1" in text
    assert "KARARSIZ: 1" in text
    assert "3 soru: 1 aynı, 1 tam tersi, 1 birinde eşit" in text
