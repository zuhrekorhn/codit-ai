"""LiteLLM'in sürümü, Claude isteğini denemeden değişemez."""

from pathlib import Path
from typing import Any

import litellm_claude_check as script
import yaml

ROOT = Path(__file__).parents[2]


def _part(text: str, *, marked: bool = True) -> dict[str, Any]:
    return {"type": "text", "text": text} | ({"cache_control": script.MARK} if marked else {})


def _results() -> dict[str, dict[str, Any]]:
    """Doğru çalışan LiteLLM'in verdikleri."""
    sent = {
        "system": [_part("Kısa yaz.")],
        "messages": [
            {"role": "user", "content": [_part("Bir", marked=False)]},
            {"role": "user", "content": [_part("Üç")]},
        ],
    }
    usage = {
        "prompt_tokens": 3_210,
        "completion_tokens": 7,
        "prompt_tokens_details": {"cached_tokens": 3_000, "cache_creation_tokens": 200},
        "completion_tokens_details": {"reasoning_tokens": 0, "text_tokens": 7},
    }
    return {name: {"sent": sent, "usage": usage, "error": None} for name in script.BODIES}


def test_calisan_surum_denenmis_surumdur() -> None:
    # Kırmızıysa önce scripts/litellm_claude_check.py çalıştırılır, sonra VERIFIED_VERSION değişir.
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    image = compose["services"]["litellm"]["image"]

    assert image.rpartition(":")[2] == script.VERIFIED_VERSION


def test_beklenen_sonucta_sorun_yoktur() -> None:
    assert script.problems(_results()) == []


def test_firmaya_gitmeyen_istek_sorundur() -> None:
    refused = {"sent": None, "usage": None, "error": "UnsupportedParamsError"}

    (problem,) = script.problems(_results() | {script.GEMINI: refused})

    assert "UnsupportedParamsError" in problem


def test_kaybolan_isaret_yanlis_sayi_ve_giden_dusunme_sorundur() -> None:
    results = _results()
    claude, old = results[script.CLAUDE], results[script.OLD_CLAUDE]
    claude["sent"] = claude["sent"] | {"system": [_part("Kısa yaz.", marked=False)]}
    claude["usage"] = claude["usage"] | {"prompt_tokens": 10}
    old["sent"] = old["sent"] | {"thinking": {"type": "enabled", "budget_tokens": 1_024}}

    assert [problem.partition(":")[0] for problem in script.problems(results)] == [
        script.CLAUDE,
        script.CLAUDE,
        script.OLD_CLAUDE,
    ]
