"""Sahte sağlayıcının denetim ucu (infra/fake-provider/server.py) ve LiteLLM'deki kayıtları."""

import importlib.util
import threading
from collections.abc import Iterator
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from typing import Any

import httpx2
import pytest
import yaml

ROOT = Path(__file__).parents[2]
SERVER = ROOT / "infra/fake-provider/server.py"
# Yerelde ikisi birlikte okunur, canlıda yalnızca gerçek modellerin olduğu ikincisi var.
CONFIG = ROOT / "infra/litellm/config.yaml"
LIVE_CONFIG = ROOT / "infra/litellm/config.prod.yaml"
KEYS = ROOT / "infra/litellm/keys.py"


def _module(path: Path, name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def fake() -> ModuleType:
    return _module(SERVER, "fake_provider")


@pytest.fixture(scope="module")
def address(fake: ModuleType) -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), fake.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def _post(address: str, model: str, text: str = "merhaba") -> tuple[int, dict[str, Any]]:
    body = {"model": model, "input": text}
    response = httpx2.post(f"{address}/v1/moderations", json=body, timeout=5)
    return response.status_code, response.json()


def test_temiz_metne_butun_kategorilerde_sifir_doner(address: str, fake: ModuleType) -> None:
    status, answer = _post(address, "fake-moderation")
    scores = answer["results"][0]["category_scores"]

    assert status == 200
    # LiteLLM bazı kategorileri OpenAI'ın kendi yazımıyla ikinci kez gönderiyor, betik de öyle.
    assert set(scores) == set(fake.MODERATION_CATEGORIES) | set(fake.MODERATION_ALIASES.values())
    assert set(scores.values()) == {0.0}
    assert answer["results"][0]["flagged"] is False


def test_puani_istegin_metni_soyluyor(address: str) -> None:
    """Gerçek model yerine metin karar veriyor, böylece eşiğin iki yanı da denenebiliyor."""
    status, answer = _post(address, "fake-moderation", "bir soru skor:0.42 daha")

    assert status == 200
    assert answer["results"][0]["category_scores"]["sexual"] == 0.42
    assert answer["results"][0]["flagged"] is True


def test_parca_listesindeki_en_yuksek_puan_geciyor(address: str) -> None:
    """Bir istekte metin ve görsel birlikte gelebiliyor, konunun puanı en yükseği oluyor."""
    body = {
        "model": "fake-moderation",
        "input": [
            {"type": "text", "text": "skor:0.1"},
            {"type": "text", "text": "skor:0.7"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,eA=="}},
        ],
    }
    response = httpx2.post(f"{address}/v1/moderations", json=body, timeout=5)

    assert response.status_code == 200
    assert response.json()["results"][0]["category_scores"]["hate"] == 0.7


def test_hata_veren_denetim_modeli(address: str) -> None:
    status, answer = _post(address, "fake-moderation-error")

    assert (status, answer["error"]["message"]) == (503, "this fake always fails")


def test_kategorisi_eksik_cevap_doner(address: str, fake: ModuleType) -> None:
    """Sağlayıcı bir kategoriyi yeniden adlandırmış gibi. Model servisi bunu kesinti sayacak."""
    status, answer = _post(address, "fake-moderation-short")

    scores = answer["results"][0]["category_scores"]

    assert status == 200
    assert "self_harm" not in scores
    # Eksik kategorinin OpenAI yazımlı ikizi de gitmiyor, yoksa eksiklik görünmezdi.
    assert "self-harm" not in scores


def test_denetim_modelleri_litellm_de_kayitli(fake: ModuleType) -> None:
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    names = {model["model_name"] for model in config["model_list"]}

    assert config["include"] == [LIVE_CONFIG.name]
    assert {
        "fake-moderation",
        "fake-moderation-error",
        "fake-moderation-slow",
        "fake-moderation-short",
    } <= names


def test_gercek_denetim_modeli_anahtari_panelden_aliyor() -> None:
    """Sağlayıcı anahtarı bu dosyada yazmıyor, LiteLLM onu kayıtlı anahtardan okuyor."""
    config = yaml.safe_load(LIVE_CONFIG.read_text(encoding="utf-8"))
    row = next(m for m in config["model_list"] if m["model_name"] == "omni-moderation-latest")

    assert row["litellm_params"]["litellm_credential_name"] == "openai"
    assert "api_key" not in row["litellm_params"]


def test_denetim_yolu_yalnizca_model_anahtarinda() -> None:
    """media-jobs kararı model servisinden soruyor, LiteLLM'e kendisi gitmiyor."""
    keys = _module(KEYS, "litellm_keys")
    routes = {key.name: key.routes for key in keys.KEYS}

    assert "/v1/moderations" in routes["model"]
    assert "/v1/moderations" not in routes["media-jobs"]
