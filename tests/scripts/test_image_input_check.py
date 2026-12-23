"""Görsel token ölçümünün istekleri ve cevabın okunması. Modele istek gitmez."""

import image_input_check as script
import pytest
from media_jobs_service.domain.image_file import png_dimensions


def test_deneme_gorseli_istenen_boyutta_bir_png() -> None:
    assert png_dimensions(script.red_png(64, 32)) == (64, 32)


@pytest.mark.parametrize("path", ["/v1/chat/completions", "/v1/responses"])
def test_gorsel_ayrintisi_acikca_high_gonderilir(path: str) -> None:
    body = script.request_body(path, "model", [b"a"])

    # Ayrıntı yazılmazsa bir görsel 36.000 token'a kadar çıkabiliyor.
    assert "'detail': 'high'" in str(body)
    assert "data:image/png;base64,YQ==" in str(body)


def test_iki_ucun_token_sayisi_ayni_bicimde_okunur() -> None:
    chat = {
        "choices": [{"message": {"content": "Kırmızı"}}],
        "usage": {
            "prompt_tokens": 320,
            "completion_tokens": 5,
            "prompt_tokens_details": {"cached_tokens": 100},
        },
    }
    responses = {
        "output": [
            {"type": "reasoning"},
            {"type": "message", "content": [{"text": "Kırmızı"}]},
        ],
        "usage": {
            "input_tokens": 320,
            "output_tokens": 5,
            "input_tokens_details": {"cached_tokens": 100},
        },
    }

    assert script.read_answer("/v1/chat/completions", chat) == script.read_answer(
        "/v1/responses", responses
    )
