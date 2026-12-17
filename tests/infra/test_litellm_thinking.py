"""Modeller sınavda hangi düşünme ayarıyla kazandıysa kullanıcıya da o ayarla gitmeli (#313)."""

from pathlib import Path

import yaml

CONFIG = Path(__file__).parents[2] / "infra/litellm/config.yaml"


def test_modeller_sinavda_secilen_dusunme_ayariyla_calisir() -> None:
    models = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))["model_list"]
    efforts = {
        model["model_name"]: model["litellm_params"]["reasoning_effort"]
        for model in models
        if "reasoning_effort" in model["litellm_params"]
    }

    assert efforts == {"gpt-6-luna": "none", "openai/gpt-6.1-terra": "low"}
