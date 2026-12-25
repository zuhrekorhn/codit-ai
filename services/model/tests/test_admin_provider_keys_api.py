"""Sağlayıcı anahtarı uçları: gerçek uygulama ve PostgreSQL ile, LiteLLM ve sağlayıcılar taklit."""

import json
import logging
import uuid
from collections.abc import Callable, Collection
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text, update

from model_service.adapters.key_rests import RedisKeyRests
from model_service.adapters.tables import audit_logs, models
from model_service.domain.provider_key import KEY_PROVIDERS

pytestmark = pytest.mark.usefixtures("seeded")
URL = "/v1/admin/providers"
KEY = "sk-xqxq-xqxq-xqxq-xqxq"
NEW_KEY = "sk-zwzw-zwzw-zwzw-zwzw"
THIRD_KEY = "sk-vkvk-vkvk-vkvk-vkvk"
SAVED = "provider.key_saved"
REMOVED = "provider.key_removed"
FAILED = "provider.key_change_failed"


class FakeLiteLLM:
    """LiteLLM'in /credentials uçları. Cevap kodları 1.114.2'de denendi."""

    def __init__(self) -> None:
        self.saved: dict[str, dict[str, Any]] = {}
        self.fail = False
        # Liste okunur ama yazma isteği reddedilir.
        self.refuse_writes = False
        # Anahtarların açtığı modeller, yuvanın önekiyle.
        self.opened: list[str] = []
        # Kayıt, bu istekten sonra başka bir admin tarafından açılmış gibi davranır.
        self.taken_after_patch = False

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        is_listing = request.url.path == "/v1/models"
        # Anahtar yazan yetki model listesini okuyamaz (infra/litellm/keys.py).
        expected = "Bearer yok" if is_listing else "Bearer yazan"
        assert request.headers["Authorization"] == expected
        if self.fail or (self.refuse_writes and request.method != "GET"):
            return httpx2.Response(500, json={"error": request.content.decode()})
        if is_listing:
            return httpx2.Response(200, json={"data": [{"id": name} for name in self.opened]})
        name = request.url.path.removeprefix("/credentials").strip("/")
        if request.method == "GET":
            masked = [
                {**row, "credential_values": {"api_key": _masked(row)}}
                for row in self.saved.values()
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


def _masked(row: dict[str, Any]) -> str:
    key: str = row.get("credential_values", {}).get("api_key", "")
    return f"{key[:2]}****{key[-2:]}"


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
    admin_client: TestClient, litellm: FakeLiteLLM, providers: FakeProviders, engine: Engine
) -> None:
    # LiteLLM, anahtar sağlayıcıda denendikten sonra bozulur.
    providers.on_request = lambda: setattr(litellm, "fail", True)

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


def _add(client: TestClient, name: str, key: str | None = None) -> httpx2.Response:
    """Anahtar verilmezse her ad kendi anahtarını alır, çünkü aynı anahtar iki kez eklenemez."""
    body = {"name": name, "api_key": key or f"{NEW_KEY}{name.strip()[-1:]}"}
    return client.post(f"{URL}/openai/keys", json=body)


def _names(response: httpx2.Response) -> list[str]:
    return [key["name"] for key in response.json()["keys"]]


def test_ikinci_anahtar_eklenince_ilki_yerinde_kalir(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    # Çok anahtardan önce girilmiş gibi, adı olmayan bir kayıt.
    litellm.saved["openai"] = {"credential_name": "openai", "credential_values": {"api_key": KEY}}
    first = admin_client.get(URL).json()["items"][0]["keys"]

    added = _add(admin_client, "  Hesap 2 ", NEW_KEY)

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


def test_kayitli_anahtar_ikinci_kez_eklenmez(
    admin_client: TestClient, litellm: FakeLiteLLM, providers: FakeProviders, engine: Engine
) -> None:
    _put(admin_client)
    second = _add(admin_client, "Hesap 2", NEW_KEY).json()["keys"][1]
    asked = len(providers.requests)

    refused = [
        _add(admin_client, "Hesap 3", KEY),
        _put(admin_client, key=NEW_KEY),
        admin_client.patch(f"{URL}/openai/keys/{second['id']}", json={"api_key": KEY}),
    ]

    codes = {(response.status_code, response.json()["code"]) for response in refused}
    assert codes == {(409, "provider_key_already_saved")}
    assert len(providers.requests) == asked
    assert set(litellm.saved) == {"openai", "openai-2"}
    assert _actions(engine) == [SAVED, SAVED]
    # Anahtar kendi yuvasına yeniden yazılabilir. Başka sağlayıcının anahtarına da bakılmaz.
    assert _put(admin_client).status_code == 200
    assert _put(admin_client, "deepseek").status_code == 200


def test_ayni_anda_gelen_iki_istek_anahtari_iki_kez_eklemez(
    admin_client: TestClient, litellm: FakeLiteLLM, providers: FakeProviders
) -> None:
    other = {"credential_name": "openai", "credential_values": {"api_key": KEY}}
    # Bu istek sağlayıcının cevabını beklerken ikinci istek aynı anahtarı kaydeder.
    providers.on_request = lambda: litellm.saved.update(openai=other)

    refused = _add(admin_client, "Hesap 1", KEY)

    assert (refused.status_code, refused.json()["code"]) == (409, "provider_key_already_saved")
    assert set(litellm.saved) == {"openai"}


def test_ozeti_olmayan_eski_anahtar_da_taninir(
    admin_client: TestClient, litellm: FakeLiteLLM
) -> None:
    litellm.saved["openai"] = {"credential_name": "openai", "credential_values": {"api_key": KEY}}

    assert _add(admin_client, "Hesap 2", KEY).json()["code"] == "provider_key_already_saved"
    assert _add(admin_client, "Hesap 2", NEW_KEY).status_code == 201


def test_ilk_ve_son_karakterleri_ayni_olan_baska_anahtar_eklenir(admin_client: TestClient) -> None:
    _add(admin_client, "Hesap 1", KEY)

    assert _add(admin_client, "Hesap 2", KEY.replace("xqxq-xqxq", "xqxq-aaaa")).status_code == 201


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
    litellm.refuse_writes = True
    assert _add(admin_client, "Hesap 1").status_code == 503

    litellm.refuse_writes = False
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


def _model(engine: Engine, code: str, name: str) -> str:
    """Sahte bir modeli OpenAI'ın açık modeli yapar ve kimliğini döner."""
    _set(engine, code, provider="openai", gateway_model_name=name)
    with engine.connect() as connection:
        return str(connection.scalar(select(models.c.id).where(models.c.code == code)))


def _two_keys(client: TestClient) -> tuple[str, str]:
    _add(client, "Hesap 1", KEY)
    first, second = _add(client, "Hesap 2", NEW_KEY).json()["keys"]
    return f"{URL}/openai/keys/{first['id']}", f"{URL}/openai/keys/{second['id']}"


def test_tek_anahtar_degisir_digeri_ve_kimligi_ayni_kalir(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    _, second = _two_keys(admin_client)
    before = admin_client.get(URL).json()["items"][0]["keys"]

    body = {"name": " Yedek ", "api_key": "sk-ucuncu-anahtar-0003"}
    response = admin_client.patch(second, json=body)

    assert response.status_code == 200, response.text
    after = response.json()["keys"]
    assert after[0] == before[0]
    assert (after[1]["id"], after[1]["name"]) == (before[1]["id"], "Yedek")
    assert litellm.saved["openai"]["credential_values"] == {"api_key": KEY}
    assert litellm.saved["openai-2"]["credential_values"] == {"api_key": body["api_key"]}
    assert _actions(engine) == [SAVED, SAVED, "provider.key_renamed", SAVED]


def test_reddedilen_degisiklikte_hicbir_alan_degismez(
    admin_client: TestClient, litellm: FakeLiteLLM, providers: FakeProviders
) -> None:
    _, second = _two_keys(admin_client)
    before = admin_client.get(URL).json()
    providers.status = 401

    rejected = admin_client.patch(second, json={"name": "Yedek", "api_key": THIRD_KEY})
    taken = admin_client.patch(second, json={"name": "Hesap 1"})

    assert rejected.json()["code"] == "provider_key_rejected"
    assert (taken.status_code, taken.json()["code"]) == (409, "provider_key_name_taken")
    assert admin_client.patch(second, json={}).status_code == 422
    assert admin_client.patch(second, json={"name": None}).status_code == 422
    assert admin_client.patch(second, json={"close_models": True}).status_code == 422
    assert admin_client.get(URL).json() == before
    assert litellm.saved["openai-2"]["credential_values"] == {"api_key": NEW_KEY}


def test_anahtar_kapatilip_acilir_ve_silinmez(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    _, second = _two_keys(admin_client)
    _model(engine, "fake-slow", "openai/gpt-7")
    litellm.opened = ["openai/gpt-7", "openai-2/gpt-7"]

    closed = admin_client.patch(second, json={"is_active": False})
    assert [key["is_active"] for key in closed.json()["keys"]] == [True, False]
    assert "openai-2" in litellm.saved
    # İlk anahtar modeli hâlâ açıyor.
    assert _status(engine, "fake-slow") == "active"

    opened = admin_client.patch(second, json={"is_active": True})
    assert [key["is_active"] for key in opened.json()["keys"]] == [True, True]
    assert _actions(engine)[2:] == ["provider.key_closed", "provider.key_opened"]


@pytest.mark.parametrize("removes", [True, False])
def test_modeli_acan_son_anahtar_onaysiz_kapanmaz(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine, removes: bool
) -> None:
    _, second = _two_keys(admin_client)
    only_second = _model(engine, "fake-slow", "openai/gpt-7")
    _model(engine, "fake-cut", "gpt-ortak")
    litellm.opened = ["openai/gpt-ortak", "openai-2/gpt-ortak", "openai-2/gpt-7"]

    def close(**approval: bool) -> httpx2.Response:
        if removes:
            return admin_client.delete(second, params=approval)
        return admin_client.patch(second, json={"is_active": False, **approval})

    refused = close()
    assert (refused.status_code, refused.json()["code"]) == (409, "models_would_close")
    assert refused.json()["models"] == [{"model_id": only_second, "used_in_rules": []}]
    assert "openai-2" in litellm.saved
    assert _status(engine, "fake-slow") == "active"

    assert close(close_models=True).status_code == 200
    assert (_status(engine, "fake-slow"), _status(engine, "fake-cut")) == ("inactive", "active")
    assert ("openai-2" in litellm.saved) is not removes


def test_son_acik_anahtar_liste_bos_gelse_de_onay_ister(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    first, second = _two_keys(admin_client)
    _model(engine, "fake-slow", "openai/gpt-7")
    litellm.opened = ["openai/gpt-7", "openai-2/gpt-7"]
    assert admin_client.patch(second, json={"is_active": False}).status_code == 200
    # Kapalı anahtar modeli açıyor görünse de yedek sayılmaz.
    assert admin_client.delete(first).json()["code"] == "models_would_close"
    litellm.opened = []

    assert admin_client.delete(first).json()["code"] == "models_would_close"
    # Zaten kapalı olan anahtarı silmek hiçbir modeli etkilemez.
    assert admin_client.delete(second).status_code == 200


def test_listesi_okunamayan_anahtar_uyarisiz_silinmez(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    _, second = _two_keys(admin_client)
    unknown = _model(engine, "fake-slow", "openai/gpt-7")
    _model(engine, "fake-cut", "openai/gpt-ortak")
    litellm.opened = ["openai/gpt-ortak"]

    refused = admin_client.delete(second)

    assert refused.json()["code"] == "models_would_close"
    assert [model["model_id"] for model in refused.json()["models"]] == [unknown]


def test_kuraldaki_modeli_durduran_anahtar_onayla_da_kapanmaz(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    _, second = _two_keys(admin_client)
    _model(engine, "fake-chat", "openai/gpt-7")
    litellm.opened = ["openai-2/gpt-7"]

    response = admin_client.delete(second, params={"close_models": True})

    assert (response.status_code, response.json()["code"]) == (409, "provider_in_use")
    assert "openai-2" in litellm.saved


def test_her_anahtarin_actigi_modeller_doner(
    admin_client: TestClient, litellm: FakeLiteLLM, engine: Engine
) -> None:
    first, second = (url.rsplit("/", 1)[-1] for url in _two_keys(admin_client))
    luna, seven = _model(engine, "fake-slow", "gpt-6-luna"), _model(engine, "fake-cut", "openai/g7")
    litellm.opened = [
        "gpt-6-luna",
        "openai/gpt-6-luna",
        "openai-2/g7",
        "openai-2/yok",
        "openai-3/*",
    ]

    response = admin_client.get(f"{URL}/openai/key-models")

    assert response.json()["items"] == [
        {"key_id": first, "model_ids": [luna], "closed_model_ids": []},
        {"key_id": second, "model_ids": [seven], "closed_model_ids": []},
    ]


def test_olmayan_ya_da_baska_saglayicinin_anahtari_bulunamaz(admin_client: TestClient) -> None:
    first, _ = _two_keys(admin_client)
    other = first.replace("/openai/", "/google/")

    assert admin_client.patch(other, json={"is_active": False}).status_code == 404
    assert admin_client.delete(other).status_code == 404


def test_yenilenen_anahtarin_dinlenmesi_biter(
    admin_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = _two_keys(admin_client)
    woken: list[str] = []

    async def wake(_: RedisKeyRests, key_id: uuid.UUID) -> None:
        woken.append(str(key_id))

    monkeypatch.setattr(RedisKeyRests, "wake", wake)
    admin_client.patch(second, json={"name": "Yedek"})
    assert woken == []

    admin_client.patch(second, json={"api_key": THIRD_KEY})
    admin_client.put(f"{URL}/openai/key", json={"api_key": KEY})
    assert woken == [url.rsplit("/", 1)[-1] for url in (second, first)]

    woken.clear()
    admin_client.patch(second, json={"is_active": False})
    admin_client.patch(second, json={"is_active": True})
    assert set(woken) == {second.rsplit("/", 1)[-1]}


def test_reddedilen_anahtar_listede_gorunur_ve_degisince_duzelir(
    admin_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, second = _two_keys(admin_client)
    refused = {uuid.UUID(second.rsplit("/", 1)[-1])}

    async def read(_: RedisKeyRests, key_ids: Collection[uuid.UUID]) -> Collection[uuid.UUID]:
        return refused & {*key_ids}

    async def wake(_: RedisKeyRests, key_id: uuid.UUID) -> None:
        refused.discard(key_id)

    monkeypatch.setattr(RedisKeyRests, "refused", read)
    monkeypatch.setattr(RedisKeyRests, "wake", wake)
    keys = admin_client.get(URL).json()["items"][0]["keys"]
    assert [key["is_refused"] for key in keys] == [False, True]

    changed = admin_client.patch(second, json={"api_key": THIRD_KEY}).json()["keys"]
    assert [key["is_refused"] for key in changed] == [False, False]
