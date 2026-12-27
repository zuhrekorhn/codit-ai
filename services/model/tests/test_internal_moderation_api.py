"""POST /internal/moderation-checks: gerçek uygulama, PostgreSQL ve sahte LiteLLM ile.

Puanı sahte geçit veriyor, eşikleri kurulumun yazdığı satırlar. Yalnızca token'ın imza
kontrolü ve LiteLLM'e giden ağ taklit ediliyor.
"""

import base64
import json
from collections.abc import Callable, Iterator
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select

from model_service.adapters.litellm_moderation import TOPIC_CATEGORIES
from model_service.adapters.tables import moderation_blocks

pytestmark = pytest.mark.usefixtures("seeded")
URL = "/internal/moderation-checks"
TOPICS = "/v1/admin/moderation-topics"
# 1x1 saydam PNG.
PNG = base64.b64encode(
    base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
    )
).decode()
IMAGE = {"content_type": "image/png", "data": PNG}


class _ChatVerifier:
    async def verify(self, token: str) -> dict[str, Any]:
        return {"azp": "chat"}


class _UserVerifier:
    async def verify(self, token: str) -> dict[str, Any]:
        return {"azp": "web", "roles": ["user"]}


class _Gateway:
    """Sahte denetim servisi. Her kategoriye aynı puanı verir."""

    def __init__(self) -> None:
        self.score = 0.0
        self.status = 200
        self.calls: list[dict[str, Any]] = []
        self.drop: set[str] = set()

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.calls.append(json.loads(request.content))
        if self.status != 200:
            return httpx2.Response(self.status, json={"error": {"message": "nope"}})
        names = {name for names in TOPIC_CATEGORIES.values() for name in names} - self.drop
        answer = {
            "model": "omni-moderation-latest",
            "results": [{"category_scores": dict.fromkeys(names, self.score)}],
        }
        return httpx2.Response(200, json=answer)


@pytest.fixture
def gateway() -> _Gateway:
    return _Gateway()


@pytest.fixture
def litellm_transport(gateway: _Gateway) -> httpx2.AsyncBaseTransport | None:
    return httpx2.MockTransport(gateway)


@pytest.fixture
def chat(admin_app: FastAPI, admin_client: TestClient) -> Iterator[TestClient]:
    """chat olarak çağıran istemci. Ayarlar admin uçlarıyla kurulduktan sonra istenmelidir."""
    admin_app.state.token_verifier = _ChatVerifier()
    yield admin_client
    admin_app.state.token_verifier = None


def _body(**changes: Any) -> dict[str, Any]:
    return {"channel": "text", "text": "merhaba"} | changes


def test_temiz_metin_geciyor(chat: TestClient, gateway: _Gateway) -> None:
    gateway.score = 0.01

    answer = chat.post(URL, json=_body())

    assert answer.status_code == 200
    assert answer.json()["is_allowed"] is True
    assert answer.json()["topic"] is None
    assert answer.json()["provider_version"] == "omni-moderation-latest"


def test_esigi_asan_metin_engelleniyor(chat: TestClient, gateway: _Gateway) -> None:
    """Bütün kategorilere 0,9 verince en düşük eşikli konu yakalıyor."""
    gateway.score = 0.9

    answer = chat.post(URL, json=_body())

    assert answer.status_code == 200
    assert answer.json()["is_allowed"] is False
    assert answer.json()["topic"] in set(TOPIC_CATEGORIES)


def test_bakilan_konular_cevapta_yaziyor(chat: TestClient, gateway: _Gateway) -> None:
    gateway.score = 0.01

    answer = chat.post(URL, json=_body())

    assert set(answer.json()["checked_topics"]) == set(TOPIC_CATEGORIES)


def test_kapali_konuya_bakilmiyor(
    admin_app: FastAPI, admin_client: TestClient, gateway: _Gateway
) -> None:
    # Önce yönetici olarak kapatıyorum, sonra chat'e geçiyorum: tek istemci iki kimlikle çağırıyor.
    assert admin_client.patch(f"{TOPICS}/text/hate", json={"is_enabled": False}).is_success
    admin_app.state.token_verifier = _ChatVerifier()
    gateway.score = 0.01

    answer = admin_client.post(URL, json=_body())

    assert "hate" not in answer.json()["checked_topics"]


def test_metin_ve_gorsel_tek_cagrida_gidiyor(chat: TestClient, gateway: _Gateway) -> None:
    """Bir mesajda ikisi birden olabiliyor, iki tur istek atmıyorum."""
    body = _body(channel="image_input", images=[{"content_type": "image/png", "data": PNG}])

    answer = chat.post(URL, json=body)

    assert answer.status_code == 200
    assert len(gateway.calls) == 1
    kinds = [part["type"] for part in gateway.calls[0]["input"]]
    assert kinds == ["text", "image_url"]


def test_gorselin_data_url_i_adaptorde_kuruluyor(chat: TestClient, gateway: _Gateway) -> None:
    body = _body(
        text=None, channel="image_input", images=[{"content_type": "image/png", "data": PNG}]
    )

    chat.post(URL, json=body)

    url = gateway.calls[0]["input"][0]["image_url"]["url"]
    assert url.startswith("data:image/png;base64,")


def test_kesintide_metin_geciyor(chat: TestClient, gateway: _Gateway) -> None:
    gateway.status = 503

    answer = chat.post(URL, json=_body())

    assert answer.status_code == 200
    assert answer.json()["is_allowed"] is True
    assert (answer.json()["checked_topics"], answer.json()["provider_version"]) == ([], "none")


def test_kesintide_yuklenen_gorsel_reddediliyor(chat: TestClient, gateway: _Gateway) -> None:
    gateway.status = 503
    body = _body(
        text=None, channel="image_input", images=[{"content_type": "image/png", "data": PNG}]
    )

    answer = chat.post(URL, json=body)

    assert (answer.status_code, answer.json()["is_allowed"]) == (200, False)


def test_eksik_kategori_kesinti_sayiliyor(chat: TestClient, gateway: _Gateway) -> None:
    """Sağlayıcı kategoriyi yeniden adlandırırsa puan sessizce sıfır görünürdü."""
    gateway.score = 0.9
    gateway.drop = {"sexual"}

    answer = chat.post(URL, json=_body())

    assert (answer.status_code, answer.json()["is_allowed"]) == (200, True)
    assert answer.json()["checked_topics"] == []


def test_kesinti_log_a_yaziliyor(
    chat: TestClient, gateway: _Gateway, caplog: pytest.LogCaptureFixture
) -> None:
    """Denetimsiz geçen istekler sessiz kalmamalı. Log'a isteğin metni yazılmıyor."""
    gateway.status = 503

    with caplog.at_level("WARNING"):
        chat.post(URL, json=_body(text="gizli bir metin"))

    assert "moderation.unavailable" in caplog.text
    assert "gizli bir metin" not in caplog.text


def test_metinsiz_ve_gorselsiz_istek_reddediliyor(chat: TestClient) -> None:
    answer = chat.post(URL, json={"channel": "text"})

    assert answer.status_code == 422
    assert answer.json()["errors"] == [{"field": "text", "code": "required"}]


def test_bes_gorselden_fazlasi_reddediliyor(chat: TestClient) -> None:
    images = [{"content_type": "image/png", "data": PNG}] * 6

    answer = chat.post(URL, json=_body(channel="image_input", images=images))

    assert answer.status_code == 422


def test_base64_olmayan_gorsel_reddediliyor(chat: TestClient) -> None:
    body = _body(channel="image_input", images=[{"content_type": "image/png", "data": "!!!"}])

    answer = chat.post(URL, json=body)

    assert answer.status_code == 422


def test_olmayan_kanal_reddediliyor(chat: TestClient) -> None:
    assert chat.post(URL, json=_body(channel="ses")).status_code == 422


def test_ucu_yalnizca_chat_ve_media_jobs_cagirabiliyor(
    admin_app: FastAPI, admin_client: TestClient
) -> None:
    admin_app.state.token_verifier = _UserVerifier()

    assert admin_client.post(URL, json=_body()).status_code == 403


def test_ucu_imzasiz_cagiran_reddediliyor(
    admin_client: TestClient, sign_in: Callable[[list[str]], None]
) -> None:
    sign_in(["admin"])

    assert admin_client.post(URL, json=_body()).status_code == 403


def test_engellenen_istek_kaydediliyor(chat: TestClient, gateway: _Gateway, engine: Engine) -> None:
    gateway.score = 0.9

    answer = chat.post(URL, json=_body())

    assert answer.json()["is_allowed"] is False
    with engine.connect() as connection:
        rows = connection.execute(select(moderation_blocks)).all()
    assert len(rows) == 1
    assert (rows[0].channel, rows[0].topic) == ("text", answer.json()["topic"])


def test_gecen_istek_kaydedilmiyor(chat: TestClient, gateway: _Gateway, engine: Engine) -> None:
    gateway.score = 0.01

    chat.post(URL, json=_body())

    with engine.connect() as connection:
        assert connection.execute(select(moderation_blocks)).all() == []


def test_kesintide_kayit_yazilmiyor(chat: TestClient, gateway: _Gateway, engine: Engine) -> None:
    """Kesintide konu bilinmiyor, yazılacak bir satır da yok."""
    gateway.status = 503

    chat.post(URL, json=_body(text=None, channel="image_input", images=[IMAGE]))

    with engine.connect() as connection:
        assert connection.execute(select(moderation_blocks)).all() == []
