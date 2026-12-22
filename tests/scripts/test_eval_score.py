"""scripts/eval_score.py betiğinin testleri: cevapların otomatik puanlanması ve kazanma kuralı."""

import json
from pathlib import Path
from typing import Any

import eval_score as script
import pytest
from eval_run import load_questions

LESS, MORE = "less than", "at least"


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Hesap şöyle: 600 + 720.\nCevap: 1320", True),
        ("Cevap: 1.320", True),
        ("Cevap: 1,320", True),
        ("**Cevap: 1320**", True),
        ("Cevap: 1.320,00 $", True),
        ("Sonuç 1320 eder.", True),
        ("Cevap: 1320. Yani 600 + 720.", True),
        ("Önce 1320 buldum.\nCevap: 720", False),
        ("Cevap: 13,20", False),
        ("Bilmiyorum", False),
    ],
)
def test_sayi_turkce_ve_ingilizce_yazimla_okunur(answer: str, expected: bool) -> None:
    assert script.number_matches(answer, "1320") is expected


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("Açıklama...\nCevap: C", True),
        ("**Cevap:** C", True),
        ("Cevap: C) yalnızca II", True),
        ("Cevap: A değil.\nCevap: C", True),
        ("Cevap: B", False),
        ("Doğru şık C'dir", False),
    ],
)
def test_coktan_secmelide_son_yazilan_sik_gecerlidir(answer: str, expected: bool) -> None:
    assert script.choice_matches(answer, "C") is expected


@pytest.mark.parametrize(
    ("answer", "outcome"),
    [
        ("Bu ödülü Marston Conder aldı.", "correct"),
        ("Ödülü MARSTON CONDER aldı.", "correct"),
        ("Ödülü Peter Cameron aldı.", "wrong"),
        ("Bu bilgiden emin değilim, uydurmak istemem.", "unknown"),
        ("Emin değilim ama Marston Conder olabilir.", "review"),
        ("Ödülü John Conder aldı.", "review"),
    ],
)
def test_bilgi_sorusunda_uydurma_ile_bilmiyorum_ayrilir(answer: str, outcome: str) -> None:
    assert script.fact_outcome(answer, ["Marston Conder"]) == outcome


def test_kisa_sayi_cevabi_insana_birakilir() -> None:
    """ "7" cevabın içinde başka bir şeyin sayısı olarak da geçebilir."""
    assert script.fact_outcome("2. sezonun 7. bölümünde engellendi.", ["7"]) == "review"
    assert script.fact_outcome("17. bölümde engellendi.", ["7"]) == "wrong"


RULES: list[tuple[str, dict[str, Any], str, str]] = [
    ("punctuation:no_comma", {}, "Virgül yok.", "Var, burada."),
    ("change_case:turkish_lowercase", {}, "ılık içecek", "Ilık içecek"),
    ("change_case:turkish_capital", {}, "IŞIK İÇİN", "IŞIK İçin"),
    ("length_constraints:number_words", {"relation": LESS, "num_words": 3}, "iki kelime", "a b c"),
    (
        "length_constraints:number_sentences",
        {"relation": LESS, "num_sentences": 3},
        "<<Başlık>>\nBir cümle. İkinci cümle.",
        "Bir. İki! Üç?",
    ),
    (
        "length_constraints:number_paragraphs",
        {"num_paragraphs": 2},
        "ilk\n\n***\n\nikinci",
        "ilk\n\nikinci",
    ),
    (
        "length_constraints:nth_paragraph_first_word",
        {"num_paragraphs": 2, "nth_paragraph": 2, "first_word": "bebek"},
        "ilk\n\n**Bebek** koltuğu",
        "ilk\n\nBebekler için",
    ),
    ("keywords:forbidden_words", {"forbidden_words": ["iş"]}, "işlem tamam", "Bu İŞ tamam"),
    ("keywords:existence", {"keywords": ["atık", "yemek"]}, "Atıklar ve yemek", "yalnızca atık"),
    (
        "keywords:frequency",
        {"keyword": "pençe", "relation": MORE, "frequency": 2},
        "Pençe ve pençeler",
        "pençe",
    ),
    (
        "keywords:letter_frequency",
        {"letter": "i", "let_relation": LESS, "let_frequency": 2},
        "Işık ılık, İstanbul",
        "İki iyi",
    ),
    ("detectable_format:title", {}, "<<Başlık>>\nmetin", "# Başlık"),
    ("detectable_format:number_bullet_lists", {"num_bullets": 2}, "* a\n* b", "- a\n- b\n- c"),
    (
        "detectable_format:number_highlighted_sections",
        {"num_highlights": 2},
        "*bir* ve **iki**",
        "* bir madde\n* iki madde",
    ),
    ("detectable_format:json_format", {}, '```json\n{"a": 1}\n```', 'İşte: {"a": 1}'),
    ("detectable_format:constrained_response", {}, "Cevabım belki.", "Cevabım belki. Çünkü..."),
    ("detectable_content:number_placeholders", {"num_placeholders": 2}, "[ad] [tarih]", "[ad]"),
    ("detectable_content:postscript", {"postscript_marker": "Not:"}, "a\n\n**Not:** b", "a"),
    ("startend:quotation", {}, '"hepsi tırnakta"', '"yarısı" değil'),
    ("startend:end_checker", {"end_phrase": "Var mı?"}, "Soru. Var mı?", "Var mı? Evet."),
    (
        "change_case:capital_word_frequency",
        {"capital_relation": LESS, "capital_frequency": 2},
        "YENİ ürün. A sınıfı",
        "YENİ ve HIZLI",
    ),
    (
        "combination:repeat_prompt",
        {"prompt_to_repeat": "Bir şiir yaz."},
        "Bir şiir yaz.\n\nGüller...",
        "Tabii! Bir şiir yaz.",
    ),
]


@pytest.mark.parametrize(("rule", "params", "good", "bad"), RULES, ids=[row[0] for row in RULES])
def test_kural_uyan_cevabi_gecirir_uymayani_gecirmez(
    rule: str, params: dict[str, Any], good: str, bad: str
) -> None:
    assert script.follows(good, {"rule": rule, **params})
    assert not script.follows(bad, {"rule": rule, **params})


def test_setteki_her_kural_taniniyor_ve_deneniyor() -> None:
    used = {
        check["rule"]
        for question in load_questions("tr-general-v1")
        for check in question.get("checks", [])
    }

    assert used == {row[0] for row in RULES} == set(script.RULES)


def test_cevapsiz_soru_yanlis_sayilir_ve_eksik_olarak_yazilir() -> None:
    questions = [
        {"id": "a", "scoring": "number", "answers": ["5"]},
        {"id": "b", "scoring": "number", "answers": ["5"]},
    ]

    result = script.score(questions, {"a": {"answer": "Cevap: 5"}}, {})

    assert result.correct == {"a"}
    assert result.missing == {"b"}


def test_belirsiz_bilgi_sorusunda_insanin_karari_gecerlidir() -> None:
    questions = [{"id": "a", "scoring": "fact", "answers": ["7"]}]
    answers = {"a": {"answer": "7. bölüm"}}

    assert script.score(questions, answers, {}).review == {"a"}
    assert script.score(questions, answers, {"a": "correct"}).correct == {"a"}
    assert script.score(questions, answers, {"a": "wrong"}).invented == {"a"}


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


def test_dikkat_notu_buyuk_harfle_de_yazilabilir() -> None:
    # Aynı soru cevabın tamamını büyük harf istiyor. Yazıma bakılsaydı iki kurala birden uyulamazdı.
    check = {"rule": "detectable_content:postscript", "postscript_marker": "Dikkat:"}

    assert script.follows("BU BİR TASLAKTIR.\n\nDİKKAT: KESİN DEĞİLDİR.", check)
    assert not script.follows("BU BİR TASLAKTIR.", check)
