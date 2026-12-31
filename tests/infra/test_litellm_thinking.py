"""Düşünme ayarının tek yeri model kataloğudur, LiteLLM dosyasında ayar durmaz (#314)."""

from pathlib import Path

import yaml

CONFIG = Path(__file__).parents[2] / "infra/litellm/config.prod.yaml"


def test_litellm_dosyasinda_dusunme_ayari_yoktur() -> None:
    # Dosyadaki ayar, katalogda ayar boşken sessizce devreye girer. Kullanım kaydı o zaman boş
    # görünür ama model dosyadaki ayarla düşünür.
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    with_setting = [
        model["model_name"]
        for model in config["model_list"]
        if "reasoning_effort" in model["litellm_params"]
    ]

    assert with_setting == []


def test_desteklenmeyen_ayar_sessizce_atilmaz() -> None:
    # drop_params açılırsa Sol none ayarını yok sayar ve düşünmeye devam eder, hata görünmez.
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))

    assert not config["litellm_settings"].get("drop_params")
