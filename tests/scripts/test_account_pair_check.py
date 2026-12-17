"""scripts/account_pair_check.py betiğinin ağa ve Docker'a çıkmayan parçalarının testleri."""

import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import yaml

ROOT = Path(__file__).parents[2]


def _load_script() -> ModuleType:
    path = ROOT / "scripts" / "account_pair_check.py"
    spec = importlib.util.spec_from_file_location("account_pair_check", path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


script = _load_script()


def test_her_istek_cevaplandiysa_sorun_yoktur() -> None:
    assert script.problems({"done": 100}, broken_calls=3) == []


def test_cevapsiz_istekler_nedenleriyle_yazilir() -> None:
    found = script.problems({"done": 95, "provider_error": 4, "503": 1}, broken_calls=3)

    assert found == ["5 istek cevapsız kaldı (503: 1, provider_error: 4)"]


def test_bozuk_hesap_hic_denenmediyse_deneme_gecersizdir() -> None:
    assert script.problems({"done": 100}, broken_calls=0) == [
        "bozuk hesaba hiç istek gitmedi, deneme geçersiz"
    ]


def test_yalnizca_sorulan_hesabin_istekleri_sayilir() -> None:
    log = "\n".join(
        [
            "fake-busy-pair/busy failed",
            "fake-busy-pair/steady finished",
            "fake-down-pair/down failed",
            "fake-busy-pair/busy failed",
        ]
    )

    assert script.count_calls(log, "fake-busy-pair", "busy") == 2


def test_her_modelin_bir_bozuk_bir_saglam_hesabi_var() -> None:
    """Adlar betikte, LiteLLM ayarında ve başlangıç verisinde ayrı ayrı yazılı."""
    config = yaml.safe_load((ROOT / "infra/litellm/config.yaml").read_text(encoding="utf-8"))
    seed = (ROOT / "services/model/model_service/seed.py").read_text(encoding="utf-8")

    for name, (account, model_id) in script.PAIRS.items():
        pair: list[dict[str, Any]] = [m for m in config["model_list"] if m["model_name"] == name]
        assert [m["litellm_params"]["api_base"] for m in pair] == [
            f"http://fake-provider:9000/{account}/v1",
            "http://fake-provider:9000/steady/v1",
        ]
        assert [m["model_info"]["allowed_fails"] for m in pair] == [0, 0]
        assert seed.index(model_id) < seed.index(f'"{name}"')
