"""Soru setinin kuralları: sayılar, kaynaklar, cevap anahtarları ve sürüm."""

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

SET_DIR = Path(__file__).parents[1] / "evals" / "tr-general-v1"


def _info() -> dict[str, Any]:
    info: dict[str, Any] = json.loads((SET_DIR / "set.json").read_text(encoding="utf-8"))
    return info


def _questions() -> list[dict[str, Any]]:
    lines = (SET_DIR / "questions.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def _scored_by(scoring: str) -> list[dict[str, Any]]:
    found = [question for question in _questions() if question["scoring"] == scoring]
    assert found, f"{scoring} ile puanlanan soru yok"
    return found


def test_sorular_degisince_surum_de_degisir() -> None:
    """Kırmızıysa sorular değişmiştir.

    Set bir sınavda kullanıldıysa yeni sürümü yeni klasöre yaz, eski sonuçlar karşılaştırılabilir
    kalsın. Henüz kullanılmadıysa yalnızca özeti güncelle.
    """
    text = (SET_DIR / "questions.jsonl").read_text(encoding="utf-8")

    digest = hashlib.sha256(text.encode()).hexdigest()

    assert (_info()["name"], digest[:16]) == ("tr-general-v1", "9389a0dcb46d0ae1")


def test_her_kaynaktan_yazilan_sayida_soru_var() -> None:
    counts = Counter(question["source"] for question in _questions())

    assert counts == {
        "IFEval_tr": 40,
        "Turkish-gsm8k": 40,
        "mmlu-turkish": 40,
        "SimpleQA": 40,
        "MT-Bench": 20,
        "own": 20,
    }


def test_alinan_her_sorunun_adresi_lisansi_ve_satiri_yazili() -> None:
    sources = _info()["sources"]

    for question in _questions():
        source = sources[question["source"]]
        assert source["license"]
        if question["source"] != "own":
            assert source["url"].startswith("https://")
            assert len(source["revision"]) == 40
            assert isinstance(question["source_row"], int)


def test_kimlikler_ve_sorular_tekrar_etmez() -> None:
    questions = _questions()

    assert len({question["id"] for question in questions}) == 200
    assert len({question["prompt"] for question in questions}) == 200


def test_her_sorunun_gorev_turu_tanimli() -> None:
    assert {question["task_type"] for question in _questions()} == set(_info()["task_types"])


def test_coktan_secmeli_sorunun_dort_sikki_ve_bir_cevabi_var() -> None:
    for question in _scored_by("choice"):
        assert len(set(question["choices"])) == 4, question["id"]
        assert len(question["answers"]) == 1, question["id"]
        assert question["answers"][0] in {"A", "B", "C", "D"}, question["id"]


def test_matematik_sorusunun_cevabi_tam_sayi() -> None:
    for question in _scored_by("number"):
        assert len(question["answers"]) == 1, question["id"]
        assert question["answers"][0].isdigit(), question["id"]


def test_bilgi_sorusunun_cevabi_bos_degil() -> None:
    for question in _scored_by("fact"):
        assert question["answers"], question["id"]
        assert all(answer.strip() for answer in question["answers"]), question["id"]


def test_kurala_uyma_sorusunda_denetlenecek_kural_var() -> None:
    for question in _scored_by("rules"):
        assert question["checks"], question["id"]
        assert all(":" in check["rule"] for check in question["checks"]), question["id"]


def test_okunarak_puanlanan_kirk_soruda_cevap_anahtari_yok() -> None:
    blind = _scored_by("blind")

    assert len(blind) == 40
    assert all("answers" not in question and "checks" not in question for question in blind)
