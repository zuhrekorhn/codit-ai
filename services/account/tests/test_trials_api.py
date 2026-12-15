"""Deneme oturumu uçları: gerçek uygulama ve PostgreSQL ile, yalnızca Cloudflare taklit edilir."""

import asyncio
import uuid
from collections.abc import Callable, Iterator
from typing import Any
from urllib.parse import parse_qs

import httpx2
import jwt
import pytest
from codit_platform.auth import add_auth
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, insert, select

from account_service.adapters.tables import metadata, trial_messages, trial_sessions
from account_service.config import AccountApiSettings
from account_service.main import create_app

PHONE = "3f0c2b7e-5d1a-4c9b-8e2f-0a1b2c3d4e5f"
LAPTOP = "9a8b7c6d-5e4f-4a3b-9c2d-1e0f9a8b7c6d"


class Cloudflare:
    """Sahte Turnstile. "gecer" dışındaki cevapları reddeder."""

    def __init__(self) -> None:
        self.errors = ["invalid-input-response"]

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        form = parse_qs(request.content.decode())
        if form["response"] == ["gecer"]:
            return httpx2.Response(200, json={"success": True, "error-codes": []})
        return httpx2.Response(200, json={"success": False, "error-codes": self.errors})


class ServiceTokens:
    """Servis token'ı yerine doğrudan servisin adını kabul eder."""

    async def verify(self, token: str) -> dict[str, Any]:
        return {"azp": token}


@pytest.fixture
def cloudflare() -> Cloudflare:
    return Cloudflare()


@pytest.fixture
def database(empty_database_url: str) -> Iterator[Engine]:
    engine = create_engine(empty_database_url)
    metadata.create_all(engine)
    yield engine
    engine.dispose()


Build = Callable[..., FastAPI]


@pytest.fixture
def build(
    settings: AccountApiSettings, database: Engine, cloudflare: Cloudflare, empty_database_url: str
) -> Build:
    def build(**changes: object) -> FastAPI:
        values = {
            "database_url": SecretStr(empty_database_url),
            "guest_chat_enabled": True,
            **changes,
        }
        app = create_app(
            settings.model_copy(update=values), turnstile_transport=httpx2.MockTransport(cloudflare)
        )
        add_auth(app, ServiceTokens())  # type: ignore[arg-type]
        return app

    return build


def _client(app: FastAPI) -> TestClient:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return TestClient(app, backend_options={"loop_factory": asyncio.SelectorEventLoop})


@pytest.fixture
def client(build: Build) -> Iterator[TestClient]:
    with _client(build()) as client:
        yield client


def _open(
    client: TestClient, *, device: str = PHONE, ip: str = "203.0.113.7", answer: str = "gecer"
) -> httpx2.Response:
    return client.post(
        "/v1/trial-sessions",
        json={"turnstile_token": answer, "device_id": device},
        # Sağdakini Traefik, soldakini arayüzün sunucusu yazar.
        headers={"x-forwarded-for": f"{ip}, 172.19.0.1"},
    )


def test_ziyaretciye_gunde_bir_hakli_oturum_acilir(client: TestClient) -> None:
    response = _open(client)

    assert response.status_code == 201
    assert response.json()["messages_remaining"] == 1


def test_token_yayinlanan_anahtarla_dogrulanir_ve_yedi_gun_gecerlidir(client: TestClient) -> None:
    opened = _open(client).json()

    response = client.get("/internal/trial-token-keys", headers={"authorization": "Bearer chat"})
    (key,) = response.json()["keys"]
    claims = jwt.decode(
        opened["trial_token"], jwt.PyJWK(key), algorithms=["ES256"], audience="codit-trial"
    )
    assert claims["sub"] == opened["trial_session_id"]
    assert claims["exp"] - claims["iat"] == 7 * 24 * 60 * 60
    # "d" gizli anahtardır.
    assert "d" not in key


def test_anahtarlari_yalnizca_chat_okur(client: TestClient) -> None:
    response = client.get("/internal/trial-token-keys", headers={"authorization": "Bearer usage"})

    assert response.status_code == 403


def test_bot_sayilan_ziyaretciye_oturum_acilmaz(client: TestClient, database: Engine) -> None:
    response = _open(client, answer="gecmez")

    assert (response.status_code, response.json()["code"]) == (403, "turnstile_failed")
    with database.connect() as connection:
        assert connection.execute(select(trial_sessions)).all() == []


def test_anahtarimiz_yanlissa_ziyaretci_bot_sayilmaz(
    client: TestClient, cloudflare: Cloudflare
) -> None:
    cloudflare.errors = ["invalid-input-secret"]

    assert _open(client, answer="gecmez").status_code == 503


def test_deneme_kapaliyken_oturum_acilmaz(build: Build) -> None:
    with _client(build(guest_chat_enabled=False)) as client:
        assert _open(client).status_code == 503


def _use(database: Engine, session_id: str) -> None:
    """Oturumun bugün bir ücretsiz mesaj attığını yazar."""
    with database.begin() as connection:
        connection.execute(
            insert(trial_messages).values(message_id=uuid.uuid4(), trial_session_id=session_id)
        )


def test_ayni_tarayici_yeni_oturumla_yeni_hak_alamaz(client: TestClient, database: Engine) -> None:
    _use(database, _open(client).json()["trial_session_id"])

    assert _open(client, ip="198.51.100.9").json()["messages_remaining"] == 0
    assert _open(client, device=LAPTOP).json()["messages_remaining"] == 1


@pytest.mark.parametrize("limit", ["trial_messages_per_ip", "trial_daily_cap"])
def test_ip_siniri_ve_gunluk_tavan_baska_tarayiciyi_da_durdurur(
    build: Build, database: Engine, limit: str
) -> None:
    with _client(build(**{limit: 1})) as client:
        _use(database, _open(client).json()["trial_session_id"])

        assert _open(client, device=LAPTOP).json()["messages_remaining"] == 0


def test_ip_ve_cihaz_kimligi_acik_yazilmaz(client: TestClient, database: Engine) -> None:
    _open(client)

    with database.connect() as connection:
        row = connection.execute(select(trial_sessions)).one()
    assert "203.0.113.7" not in str(row)
    assert PHONE not in str(row)


def test_ziyaretci_istegin_basina_adres_ekleyerek_ip_degistiremez(
    client: TestClient, database: Engine
) -> None:
    for spoofed in ("198.51.100.1, 203.0.113.7", "198.51.100.2, 203.0.113.7"):
        _open(client, ip=spoofed)

    with database.connect() as connection:
        assert len(set(connection.execute(select(trial_sessions.c.ip_hash)).scalars())) == 1


def test_bir_ipv6_abonesinin_adresleri_tek_sayilir(client: TestClient, database: Engine) -> None:
    for ip in ("2001:db8:0:1::7", "2001:db8:0:1:ffff::8", "2001:db8:0:2::7"):
        _open(client, ip=ip)

    with database.connect() as connection:
        assert len(set(connection.execute(select(trial_sessions.c.ip_hash)).scalars())) == 2


@pytest.mark.parametrize("value", ["", "tk1", "tk1=kisa", "TK=" + "A" * 43 + "="])
def test_imza_anahtari_bozuksa_servis_acilmaz(build: Build, value: str) -> None:
    with pytest.raises(Exception, match="TRIAL_SIGNING_KEYS"):
        build(trial_signing_keys=SecretStr(value))
