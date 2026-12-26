"""LiteLLM'in sürümü, hataların ayrılması denenmeden değişemez."""

from pathlib import Path

import litellm_errors_check as script
import yaml

ROOT = Path(__file__).parents[2]
EXPECTED: script.Results = {
    (model, path): kind for model, kind in script.EXPECTED.items() for path in script.PATHS
}


def test_calisan_surum_denenmis_surumdur() -> None:
    # Kırmızıysa önce scripts/litellm_errors_check.py çalıştırılır, sonra VERIFIED_VERSION değişir.
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    image = compose["services"]["litellm"]["image"]

    assert image.rpartition(":")[2] == script.VERIFIED_VERSION


def test_denenen_modeller_litellmde_kayitlidir() -> None:
    config = yaml.safe_load((ROOT / "infra/litellm/config.yaml").read_text(encoding="utf-8"))
    names = {entry["model_name"] for entry in config["model_list"]}

    assert set(script.EXPECTED) - names == {"ayarda-olmayan-ad"}


def test_beklenen_sonucta_sorun_yoktur() -> None:
    assert script.problems(EXPECTED) == []


def test_red_sayilan_yanlis_ad_sorundur() -> None:
    (problem,) = script.problems(EXPECTED | {("ayarda-olmayan-ad", "aramalı"): "rejected"})

    assert "ayarda-olmayan-ad (aramalı)" in problem
