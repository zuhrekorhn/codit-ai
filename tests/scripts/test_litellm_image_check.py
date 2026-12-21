"""LiteLLM'in sürümü, görsel isteğini tekrar etmediği denenmeden değişemez."""

from collections import Counter
from pathlib import Path

import litellm_image_check as script
import yaml

ROOT = Path(__file__).parents[2]
SECRET = "gizli-ışık-1234"
PASSING = {
    model: script.Answer(expected.status, expected.error_type)
    for model, expected in script.EXPECTED.items()
}
ONCE = Counter({script.upstream(model): 1 for model in script.EXPECTED})


def test_calisan_surum_denenmis_surumdur() -> None:
    # Kırmızıysa önce scripts/litellm_image_check.py çalıştırılır, sonra VERIFIED_VERSION değişir.
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    image = compose["services"]["litellm"]["image"]

    assert image.rpartition(":")[2] == script.VERIFIED_VERSION


def test_denenen_her_model_litellm_de_sahte_saglayiciya_gider() -> None:
    config = yaml.safe_load((ROOT / "infra/litellm/config.yaml").read_text(encoding="utf-8"))
    upstreams = {
        entry["model_name"]: entry["litellm_params"]["model"] for entry in config["model_list"]
    }

    for model in script.EXPECTED:
        assert upstreams[model] == f"openai/{script.upstream(model)}"


def test_beklenen_cevaplar_ve_tek_istek_gecer() -> None:
    assert script.problems(PASSING, ONCE, "log satırı", SECRET) == []


def test_tekrar_edilen_istek_sorun_olarak_yazilir() -> None:
    counts = ONCE + Counter({"gpt-image-fake-error": 2})

    (problem,) = script.problems(PASSING, counts, "", SECRET)

    assert problem == "fake-image-error: sağlayıcıya 3 istek gitti, 1 olmalı"


def test_hic_gitmeyen_istek_de_sorundur() -> None:
    counts = ONCE - Counter({"gpt-image-fake-cut": 1})

    (problem,) = script.problems(PASSING, counts, "", SECRET)

    assert problem.startswith("fake-image-cut: sağlayıcıya 0 istek")


def test_redde_tur_degisirse_sorun_olarak_yazilir() -> None:
    answers = PASSING | {"fake-image-reject": script.Answer(400, "invalid_request_error")}

    (problem,) = script.problems(answers, ONCE, "", SECRET)

    assert problem.startswith("fake-image-reject: tür invalid_request_error")


def test_log_da_metin_gecerse_sorun_olarak_yazilir() -> None:
    log = f"DEBUG: {{'prompt': '{SECRET} deniz feneri'}}"

    assert script.problems(PASSING, ONCE, log, SECRET) == [
        "isteğin metni LiteLLM'in log'unda geçiyor"
    ]


def test_sahte_saglayicinin_log_satirlari_sayilir() -> None:
    log = "gpt-image-fake-cut received\ngpt-image-fake-cut cut\ngpt-image-fake received\n"

    assert script.received(log) == Counter({"gpt-image-fake-cut": 1, "gpt-image-fake": 1})
