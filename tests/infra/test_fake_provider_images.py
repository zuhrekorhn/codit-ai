"""Sahte sağlayıcının görsel ucu (infra/fake-provider/server.py) ve LiteLLM'deki kayıtları."""

import base64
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
from model_service.seed import FAKE_IMAGE_OPTIONS

ROOT = Path(__file__).parents[2]
SERVER = ROOT / "infra/fake-provider/server.py"
CONFIG = ROOT / "infra/litellm/config.yaml"


def _module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("fake_provider", SERVER)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def fake() -> ModuleType:
    return _module()


@pytest.fixture(scope="module")
def address(fake: ModuleType) -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), fake.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


def _post(address: str, model: str, size: str = "1024x1024") -> tuple[int, dict[str, Any]]:
    body = {"model": model, "prompt": "x", "size": size, "quality": "medium", "n": 1}
    response = httpx2.post(f"{address}/v1/images/generations", json=body, timeout=5)
    return response.status_code, response.json()


def test_gorsel_ve_token_sayilari_doner(address: str) -> None:
    status, answer = _post(address, "gpt-image-fake", "1536x1024")

    assert status == 200
    assert base64.b64decode(answer["data"][0]["b64_json"]).startswith(b"\x89PNG\r\n\x1a\n")
    assert (answer["usage"]["input_tokens"], answer["usage"]["output_tokens"]) == (34, 1568)


def test_token_sayisi_gondermeyen_model(address: str) -> None:
    status, answer = _post(address, "gpt-image-fake-no-usage")

    assert (status, "usage" in answer) == (200, False)


@pytest.mark.parametrize(
    ("model", "status", "error_type"),
    [
        # LiteLLM türü olduğu gibi iletir, media-jobs reddi bu türden tanır (#350).
        ("gpt-image-fake-reject", 400, "image_generation_user_error"),
        ("gpt-image-fake-error", 500, "server_error"),
        ("gpt-image-fake-busy", 429, "requests"),
    ],
)
def test_hata_veren_modeller_openai_bicimiyle_doner(
    address: str, model: str, status: int, error_type: str
) -> None:
    found, answer = _post(address, model)

    assert (found, answer["error"]["type"]) == (status, error_type)


def test_kesen_model_cevap_vermeden_baglantiyi_kapatir(address: str) -> None:
    with pytest.raises(httpx2.RemoteProtocolError):
        _post(address, "gpt-image-fake-cut")


def test_takilan_model_bekler(
    fake: ModuleType, address: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fake, "HANG_IMAGE_SECONDS", 0.5)

    with pytest.raises(httpx2.ReadTimeout):
        httpx2.post(
            f"{address}/v1/images/generations",
            json={"model": "gpt-image-fake-hang", "prompt": "x", "size": "1024x1024"},
            timeout=0.1,
        )


def test_gelen_her_gorsel_istegi_log_a_yazilir(
    address: str, capsys: pytest.CaptureFixture[str]
) -> None:
    # scripts/litellm_image_check.py LiteLLM'in tekrarını bu satırları sayarak bulur.
    _post(address, "gpt-image-fake-error")

    assert "gpt-image-fake-error received" in capsys.readouterr().out.splitlines()


def test_litellm_kayitlari_sahte_saglayicinin_modellerini_gosterir() -> None:
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    images = {
        entry["model_name"]: entry["litellm_params"]["model"]
        for entry in config["model_list"]
        if entry["model_name"].startswith("fake-image")
    }

    assert images == {
        "fake-image": "openai/gpt-image-fake",
        "fake-image-no-usage": "openai/gpt-image-fake-no-usage",
        "fake-image-reject": "openai/gpt-image-fake-reject",
        "fake-image-slow": "openai/gpt-image-fake-slow",
        "fake-image-error": "openai/gpt-image-fake-error",
        "fake-image-busy": "openai/gpt-image-fake-busy",
        "fake-image-cut": "openai/gpt-image-fake-cut",
        "fake-image-hang": "openai/gpt-image-fake-hang",
    }


def test_seeddeki_boyut_tablosu_sahte_saglayicinin_sayilarini_tasir() -> None:
    tokens = {
        (f"{width}x{height}", quality): count
        for (_, quality), (width, height, count) in FAKE_IMAGE_OPTIONS.items()
    }

    assert tokens == _module().IMAGE_TOKENS
