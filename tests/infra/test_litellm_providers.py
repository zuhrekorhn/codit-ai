"""Sağlayıcıların anahtarı panelden gelir ve yalnızca resmi adreslerine gider (#747)."""

from pathlib import Path
from typing import Any, get_args

import pytest
import yaml
from model_service.domain.provider_key import KeyProvider

ROOT = Path(__file__).parents[2]
ADDRESSES = {
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com",
    "google": "https://generativelanguage.googleapis.com/v1beta",
    "deepseek": "https://api.deepseek.com",
}
# Kendi sunucumuza giden sahte modeller. Sağlayıcı anahtarı kullanmazlar.
FAKE = "http://fake-provider:9000"


def _real_models() -> list[dict[str, Any]]:
    text = (ROOT / "infra/litellm/config.yaml").read_text(encoding="utf-8")
    params = [model["litellm_params"] for model in yaml.safe_load(text)["model_list"]]
    return [
        row
        for row in params
        if "mock_response" not in row and not str(row.get("api_base", "")).startswith(FAKE)
    ]


def test_dort_saglayicinin_da_butun_modelleri_tanimli() -> None:
    names = {
        row["litellm_credential_name"] for row in _real_models() if row["model"].endswith("/*")
    }

    assert names == set(get_args(KeyProvider)) == set(ADDRESSES)


@pytest.mark.parametrize("row", _real_models(), ids=lambda row: row["model"])
def test_anahtar_yalnizca_resmi_adrese_gider(row: dict[str, Any]) -> None:
    # İki adresten biri eksik olursa anahtarın kaydına eklenen başka bir adres geçerli olur.
    address = ADDRESSES[row["litellm_credential_name"]]

    assert (row["api_base"], row["base_url"]) == (address, address)
    # api_key yazılırsa LiteLLM panelden girilen anahtarı yok sayar.
    assert "api_key" not in row


@pytest.mark.parametrize("name", ["compose.yaml", "infra/load-test/compose.yaml", ".env.example"])
def test_saglayici_anahtari_ortam_degiskeni_olarak_verilmez(name: str) -> None:
    # Verilirse panelden kaldırılan sağlayıcı bu anahtarla çalışmaya devam eder.
    lines = [
        line
        for line in (ROOT / name).read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("#")
    ]
    text = "\n".join(lines)

    for variable in ("OPENAI", "ANTHROPIC", "GEMINI", "GOOGLE", "DEEPSEEK"):
        assert f"{variable}_API_KEY" not in text
