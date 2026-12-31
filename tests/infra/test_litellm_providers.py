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
# LiteLLM'in model adındaki öneki. Yalnızca Google'da sağlayıcının adından farklı.
PREFIXES = {
    "openai": "openai",
    "anthropic": "anthropic",
    "google": "gemini",
    "deepseek": "deepseek",
}
# Her sağlayıcının anahtar yuvaları (ADR 0010). İlkinin eki yoktur.
SLOTS = ("", "-2", "-3")
# Kendi sunucumuza giden sahte modeller. Sağlayıcı anahtarı kullanmazlar.
FAKE = "http://fake-provider:9000"


def _models() -> list[dict[str, Any]]:
    text = (ROOT / "infra/litellm/config.prod.yaml").read_text(encoding="utf-8")
    models: list[dict[str, Any]] = yaml.safe_load(text)["model_list"]
    return models


def _real_models() -> list[dict[str, Any]]:
    params = [model["litellm_params"] for model in _models()]
    return [
        row
        for row in params
        if "mock_response" not in row and not str(row.get("api_base", "")).startswith(FAKE)
    ]


def test_her_saglayicinin_her_yuvasi_kendi_anahtarina_bagli() -> None:
    slots = {
        model["model_name"]: (
            model["litellm_params"]["model"],
            model["litellm_params"]["litellm_credential_name"],
        )
        for model in _models()
        if model["model_name"].endswith("/*")
    }

    assert set(PREFIXES) == set(get_args(KeyProvider)) == set(ADDRESSES)
    assert slots == {
        f"{prefix}{slot}/*": (f"{prefix}/*", f"{provider}{slot}")
        for provider, prefix in PREFIXES.items()
        for slot in SLOTS
    }


@pytest.mark.parametrize(
    "row", _real_models(), ids=lambda row: f"{row['model']} {row['litellm_credential_name']}"
)
def test_anahtar_yalnizca_resmi_adrese_gider(row: dict[str, Any]) -> None:
    # İki adresten biri eksik olursa anahtarın kaydına eklenen başka bir adres geçerli olur.
    address = ADDRESSES[row["litellm_credential_name"].split("-")[0]]

    assert (row["api_base"], row["base_url"]) == (address, address)
    # api_key yazılırsa LiteLLM panelden girilen anahtarı yok sayar.
    assert "api_key" not in row


@pytest.mark.parametrize("row", _real_models(), ids=lambda row: row["litellm_credential_name"])
def test_store_yalnizca_onu_tanimayan_firmalarda_cikarilir(row: dict[str, Any]) -> None:
    # OpenAI'da çıkarılsaydı cevaplar orada saklanabilirdi.
    refuses = row["litellm_credential_name"].startswith(("anthropic", "google"))

    assert row.get("additional_drop_params") == (["store"] if refuses else None)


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
