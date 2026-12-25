"""Sağlayıcı anahtarı uçları: gerçek uygulama ve PostgreSQL ile, LiteLLM ve sağlayıcılar taklit."""

import json
import logging
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text, update

from model_service.adapters.tables import audit_logs, models
from model_service.domain.provider_key import KEY_PROVIDERS

pytestmark = pytest.mark.usefixtures("seeded")
URL = "/v1/admin/providers"
KEY = "sk-xqxq-xqxq-xqxq-xqxq"
NEW_KEY = "sk-zwzw-zwzw-zwzw-zwzw"
SAVED = "provider.key_saved"
REMOVED = "provider.key_removed"
FAILED = "provider.key_change_failed"


class FakeLiteLLM:
    """LiteLLM'in /credentials uçları. Cevap kodları 1.114.2'de denendi."""

    def __init__(self) -> None:
        self.saved: dict[str, dict[str, Any]] = {}
        self.fail = False
        # Kayıt, bu istekten sonra başka bir admin tarafından açılmış gibi davranır.
        self.taken_after_patch = False

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        assert request.headers["Authorization"] == "Bearer yazan"
        if self.fail:
            return httpx2.Response(500, json={"error": request.content.decode()})
        name = request.url.path.removeprefix("/credentials").strip("/")
        if request.method == "GET":
            masked = [
                {**row, "credential_values": {"api_key": "sk****ef"}} for row in self.saved.values()
            ]
            return httpx2.Response(200, json={"credentials": masked})
        if request.method == "DELETE":
            return httpx2.Response(200 if self.saved.pop(name, None) else 404)
        body = json.loads(request.content)
        if request.method == "PATCH" and name not in self.saved:
            if self.taken_after_patch:
                self.saved[name] = {"credential_name": name}
            return httpx2.Response(404)
        if request.method == "POST" and body["credential_name"] in self.saved:
            return httpx2.Response(409)
        self.saved[body["credential_name"]] = body
        return httpx2.Response(200)


class FakeProviders:
    def __init__(self) -> None:
        self.status = 200
        self.down = False
        self.requests: list[httpx2.Request] = []
        self.on_request: Callable[[], None] = lambda: None

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        self.on_request()
        if self.down:
            raise httpx2.ConnectTimeout("yok", request=request)
        # OpenAI ve DeepSeek hata metnine anahtarın bir kısmını koyuyor.
        return httpx2.Response(self.status, json={"error": f"bad key {KEY}"})


@pytest.fixture
def litellm() -> FakeLiteLLM:
    return FakeLiteLLM()


@pytest.fixture
def providers() -> FakeProviders:
    return FakeProviders()


@pytest.fixture
def litellm_transport(litellm: FakeLiteLLM) -> httpx2.MockTransport:
    return httpx2.MockTransport(litellm)


@pytest.fixture
def provider_transport(providers: FakeProviders) -> httpx2.MockTransport:
    return httpx2.MockTransport(providers)


def _put(client: TestClient, provider: str = "openai", key: str = KEY) -> httpx2.Response:
    return client.put(f"{URL}/{provider}/key", json={"api_key": key})


def _actions(engine: Engine) -> list[str]:
    query = select(audit_logs.c.action).where(audit_logs.c.target_type == "provider")
    with engine.connect() as connection:
        return list(connection.scalars(query.order_by(audit_logs.c.id)))


def _set(engine: Engine, code: str, **values: Any) -> None:
    with engine.begin() as connection:
        connection.execute(update(models).where(models.c.code == code).values(**values))


def _status(engine: Engine, code: str) -> str | None:
    with engine.connect() as connection:
        status: str | None = connection.scalar(select(models.c.status).where(models.c.code == code))
        return status


def test_baglanan_saglayici_listede_gorunur(admin_client: TestClient, litellm: FakeLiteLLM) -> None:
    before = admin_client.get(URL).json()["items"]
    assert [item["provider"] for item in before] == list(KEY_PROVIDERS)
    assert not any(item["is_connected"] or item["connected_at"] for item in before)

    saved = _put(admin_client, "anthropic", f"  {KEY}\n")

    assert saved.status_code == 200, saved.text
    assert litellm.saved["anthropic"]["credential_values"] == {"api_key": KEY}
    found = {item["provider"]: item for item in admin_client.get(URL).json()["items"]}
    assert found["anthropic"] == saved.json()
    assert found["anthropic"]["is_connected"]
    assert found["anthropic"]["connected_at"]
    assert not found["openai"]["is_connected"]


def test_anahtar_degistirilir_ve_ikisi_de_kayda_gecer(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    _put(admin_client)
    _put(admin_client, key=NEW_KEY)

    assert litellm.saved["openai"]["credential_values"] == {"api_key": NEW_KEY}
    assert _actions(engine) == [SAVED, SAVED]


def test_ayni_anda_baska_admin_baglarsa_son_anahtar_gecerlidir(
    admin_client: TestClient, litellm: FakeLiteLLM
) -> None:
    litellm.taken_after_patch = True

    assert _put(admin_client).status_code == 200
    assert litellm.saved["openai"]["credential_values"] == {"api_key": KEY}


@pytest.mark.parametrize(
    ("provider", "status"),
    [("openai", 401), ("anthropic", 401), ("deepseek", 403), ("google", 400)],
)
def test_gecersiz_anahtar_calisanin_yerine_gecmez(
    admin_client: TestClient,
    litellm: FakeLiteLLM,
    providers: FakeProviders,
    engine: Engine,
    provider: str,
    status: int,
) -> None:
    _put(admin_client, provider)
    providers.status = status

    response = _put(admin_client, provider, NEW_KEY)

    assert (response.status_code, response.json()["code"]) == (422, "provider_key_rejected")
    assert litellm.saved[provider]["credential_values"] == {"api_key": KEY}
    assert _actions(engine) == [SAVED]


@pytest.mark.parametrize("status", [None, 400, 302, 429, 500])
def test_sorulamayan_anahtar_kaydedilmez(
    admin_client: TestClient, litellm: FakeLiteLLM, providers: FakeProviders, status: int | None
) -> None:
    providers.down = status is None
    providers.status = status or 200

    response = _put(admin_client)

    assert (response.status_code, response.json()["code"]) == (503, "provider_unreachable")
    assert litellm.saved == {}
    # Yönlendirme izlenmez ve istek tekrarlanmaz.
    assert len(providers.requests) == 1


def test_anahtar_yalnizca_resmi_adrese_ve_baslikta_gider(
    admin_client: TestClient, providers: FakeProviders
) -> None:
    for provider in KEY_PROVIDERS:
        _put(admin_client, provider)

    assert [request.url.host for request in providers.requests] == [
        "api.openai.com",
        "api.anthropic.com",
        "generativelanguage.googleapis.com",
        "api.deepseek.com",
    ]
    for request in providers.requests:
        assert request.url.scheme == "https"
        assert request.method == "GET"
        assert KEY not in str(request.url)
        assert any(KEY in value for value in request.headers.values())


@pytest.mark.parametrize(
    "body",
    [
        {"api_key": "kisa"},
        {"api_key": "os.environ/POSTGRES_PASSWORD"},
        {"api_key": "oidc/google/https://example.com"},
        {"api_key": "sk-bosluklu 1234567890"},
        {"api_key": "sk-" + "a" * 600},
        {"api_key": KEY, "api_base": "https://kotu.example"},
        {},
    ],
)
def test_bicimsiz_istek_reddedilir(
    admin_client: TestClient,
    litellm: FakeLiteLLM,
    providers: FakeProviders,
    body: dict[str, str],
) -> None:
    response = admin_client.put(f"{URL}/openai/key", json=body)

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
    assert (litellm.saved, providers.requests) == ({}, [])
    for value in body.values():
        assert value not in response.text


@pytest.mark.parametrize("provider", ["fake", "fal", "bilinmeyen"])
def test_listede_olmayan_saglayici_baglanamaz(admin_client: TestClient, provider: str) -> None:
    assert _put(admin_client, provider).status_code == 422


def test_kaldirinca_once_modeller_kapanir_sonra_anahtar_silinir(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    _set(engine, "fake-slow", provider="google")
    _put(admin_client, "google")

    response = admin_client.delete(f"{URL}/google/key")

    assert response.status_code == 200, response.text
    assert len(response.json()["changed"]) == 1
    assert _status(engine, "fake-slow") == "inactive"
    assert litellm.saved == {}
    assert _actions(engine) == [SAVED, REMOVED]
    # Yarıda kalan silme yeniden denenebilsin diye ikinci istek de başarılıdır.
    assert admin_client.delete(f"{URL}/google/key").json()["changed"] == []


def test_kuralda_kullanilan_saglayici_kaldirilamaz(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    _set(engine, "fake-chat", provider="openai")
    _put(admin_client)

    response = admin_client.delete(f"{URL}/openai/key")

    assert (response.status_code, response.json()["code"]) == (409, "provider_in_use")
    assert "openai" in litellm.saved
    assert _actions(engine) == [SAVED]


def test_litellm_kabul_etmezse_basarisizlik_da_kayda_gecer(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    litellm.fail = True

    response = _put(admin_client)

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")
    assert _actions(engine) == [SAVED, FAILED]
    assert admin_client.get(URL).status_code == 503


@pytest.mark.parametrize("case", ["kayit", "red", "ulasilamaz", "litellm"])
def test_anahtar_hicbir_yerde_gorunmez(
    admin_client: TestClient,
    litellm: FakeLiteLLM,
    providers: FakeProviders,
    engine: Engine,
    caplog: pytest.LogCaptureFixture,
    case: str,
) -> None:
    caplog.set_level(logging.DEBUG)
    # İstemcinin satırları normalde kapalı (codit_platform/log.py). Açıkken de anahtar çıkmamalı.
    for name in ("httpx2", "httpcore2"):
        caplog.set_level(logging.DEBUG, logger=name)
    providers.status = 401 if case == "red" else 200
    providers.down = case == "ulasilamaz"
    litellm.fail = case == "litellm"

    seen = [_put(admin_client).text, admin_client.get(URL).text]
    seen.append(admin_client.get("/v1/admin/model/audit-logs").text)
    seen += [f"{record.getMessage()} {vars(record)}" for record in caplog.records]
    with engine.connect() as connection:
        for table in connection.scalars(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ).all():
            rows = connection.execute(text(f'SELECT t::text FROM "{table}" t'))  # noqa: S608
            seen += [row[0] for row in rows]

    assert len(caplog.records) > 0
    for part in (KEY, KEY[:12], KEY[-6:]):
        assert not [line for line in seen if part in line]


def test_admin_olmayan_ulasamaz(admin_client: TestClient, sign_in: Any) -> None:
    sign_in(["user"])

    assert admin_client.get(URL).status_code == 403
    assert _put(admin_client).status_code == 403
    assert admin_client.delete(f"{URL}/openai/key").status_code == 403


def _add(client: TestClient, name: str, key: str = NEW_KEY) -> httpx2.Response:
    return client.post(f"{URL}/openai/keys", json={"name": name, "api_key": key})


def _names(response: httpx2.Response) -> list[str]:
    return [key["name"] for key in response.json()["keys"]]


def test_ikinci_anahtar_eklenince_ilki_yerinde_kalir(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    # Çok anahtardan önce girilmiş gibi, adı olmayan bir kayıt.
    litellm.saved["openai"] = {"credential_name": "openai", "credential_values": {"api_key": KEY}}
    first = admin_client.get(URL).json()["items"][0]["keys"]

    added = _add(admin_client, "  Hesap 2 ")

    assert added.status_code == 201, added.text
    assert _names(added) == ["Anahtar 1", "Hesap 2"]
    assert added.json()["keys"][0] == first[0]
    assert added.json() == admin_client.get(URL).json()["items"][0]
    assert litellm.saved["openai"]["credential_values"] == {"api_key": KEY}
    assert litellm.saved["openai-2"]["credential_values"] == {"api_key": NEW_KEY}
    assert _actions(engine) == [SAVED]


def test_dorduncu_anahtar_ve_ayni_ad_reddedilir(
    admin_client: TestClient, litellm: FakeLiteLLM, providers: FakeProviders
) -> None:
    _add(admin_client, "Hesap 1")
    same = _add(admin_client, "Hesap 1")
    _add(admin_client, "Hesap 2")
    _add(admin_client, "Hesap 3")
    full = _add(admin_client, "Hesap 4")

    assert (same.status_code, same.json()["code"]) == (409, "provider_key_name_taken")
    assert (full.status_code, full.json()["code"]) == (409, "provider_keys_full")
    assert set(litellm.saved) == {"openai", "openai-2", "openai-3"}
    # Reddedilen istekler sağlayıcıya hiç gitmez.
    assert len(providers.requests) == 3


def test_ayni_anda_dolan_yuvanin_ustune_yazilmaz(
    admin_client: TestClient, litellm: FakeLiteLLM, providers: FakeProviders
) -> None:
    other = {"credential_name": "openai", "credential_values": {"api_key": KEY}}
    # Anahtar sağlayıcıda denenirken başka bir admin ilk yuvayı doldurur.
    providers.on_request = lambda: litellm.saved.update(openai=other)

    added = _add(admin_client, "Hesap 2")

    assert _names(added) == ["Anahtar 1", "Hesap 2"]
    assert litellm.saved["openai"] == other


@pytest.mark.parametrize("name", ["", "   ", "a" * 41])
def test_bicimsiz_ad_reddedilir(admin_client: TestClient, litellm: FakeLiteLLM, name: str) -> None:
    response = _add(admin_client, name)

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")
    assert litellm.saved == {}


def test_eklenemeyen_anahtar_listeye_girmez(
    admin_client: TestClient, litellm: FakeLiteLLM, providers: FakeProviders, engine: Engine
) -> None:
    providers.status = 401
    assert _add(admin_client, "Hesap 1").json()["code"] == "provider_key_rejected"
    providers.status = 200
    providers.on_request = lambda: setattr(litellm, "fail", True)
    assert _add(admin_client, "Hesap 1").status_code == 503

    litellm.fail = False
    assert admin_client.get(URL).json()["items"][0]["keys"] == []
    assert _actions(engine) == [SAVED, FAILED]


def test_saglayici_kaldirilinca_butun_anahtarlari_silinir(
    admin_client: TestClient, litellm: FakeLiteLLM
) -> None:
    before = {key["id"] for key in _add(admin_client, "Hesap 1").json()["keys"]}
    _add(admin_client, "Hesap 2")

    assert admin_client.delete(f"{URL}/openai/key").status_code == 200
    assert litellm.saved == {}
    assert admin_client.get(URL).json()["items"][0]["keys"] == []
    # Aynı yuvaya giren yeni anahtar eskisinin kimliğini almaz, harcamaları karışmaz.
    again = _add(admin_client, "Hesap 1").json()["keys"]
    assert {key["id"] for key in again}.isdisjoint(before)
