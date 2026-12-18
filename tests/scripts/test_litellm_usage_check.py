"""LiteLLM'in sürümü, tahmin ettiği sayıyı tanıdığımı denemeden değişemez."""

from pathlib import Path
from typing import Any

import litellm_usage_check as script
import yaml

ROOT = Path(__file__).parents[2]
COUNTED: dict[str, Any] = {
    "prompt_tokens": 9,
    "completion_tokens": 5,
    "completion_tokens_details": {"reasoning_tokens": 0, "text_tokens": 5},
}
REPORTED = COUNTED | {
    "completion_tokens_details": {"reasoning_tokens": 0},
    "prompt_tokens_details": {"cached_tokens": 0},
}


def test_calisan_surum_denenmis_surumdur() -> None:
    # Kırmızıysa önce scripts/litellm_usage_check.py çalıştırılır, sonra VERIFIED_VERSION değişir.
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    image = compose["services"]["litellm"]["image"]

    assert image.rpartition(":")[2] == script.VERIFIED_VERSION


def test_taninmayan_tahmin_sorun_olarak_yazilir() -> None:
    usages = {case: COUNTED if counted else REPORTED for case, counted in script.EXPECTED.items()}
    assert script.problems(usages) == []

    (problem,) = script.problems(usages | {"sayi-yok": REPORTED})

    assert problem.startswith("sayi-yok")
