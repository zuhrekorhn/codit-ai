"""Deneme oturumu uçları: gerçek uygulama ve PostgreSQL ile, yalnızca Cloudflare taklit edilir."""

import asyncio
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs

import httpx2
import jwt
import pytest
from codit_platform.auth import add_auth
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, delete, insert, select, update

from account_service.adapters.tables import (
    metadata,
    trial_messages,
    trial_sessions,
    trial_settings,
    users,
)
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
    def build(*, signing_keys: SecretStr | None = None, **changes: object) -> FastAPI:
        """changes: misafir ayarının varsayılandan farklı değerleri."""
        values = {"is_open": True, "messages_per_device": 1, "messages_per_ip": 10}
        with database.begin() as connection:
            connection.execute(delete(trial_settings))
            connection.execute(insert(trial_settings).values(values | {"daily_cap": 200} | changes))
        update = {"database_url": SecretStr(empty_database_url)}
        if signing_keys is not None:
            update["trial_signing_keys"] = signing_keys
        app = create_app(
            settings.model_copy(update=update),
            turnstile_transport=httpx2.MockTransport(cloudflare),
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
    with _client(build(is_open=False)) as client:
        assert _code(_open(client)) == (403, "trial_closed")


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


@pytest.mark.parametrize("limit", ["messages_per_ip", "daily_cap"])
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
        build(signing_keys=SecretStr(value))


def _consume(
    client: TestClient,
    session_id: str,
    message_id: uuid.UUID | None = None,
    *,
    retry_of: uuid.UUID | None = None,
) -> httpx2.Response:
    body = {"message_id": str(message_id or uuid.uuid4())}
    if retry_of is not None:
        body["retry_of"] = str(retry_of)
    return client.post(
        f"/internal/trial-sessions/{session_id}/consume",
        json=body,
        headers={"authorization": "Bearer chat"},
    )


def _code(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


@pytest.fixture
def session_id(client: TestClient) -> str:
    return str(_open(client).json()["trial_session_id"])


def test_gunluk_hak_kullanilir_ve_biter(client: TestClient, session_id: str) -> None:
    first = _consume(client, session_id)

    assert (first.status_code, first.json()) == (200, {"messages_remaining": 0})
    assert _code(_consume(client, session_id)) == (429, "trial_exhausted")


def test_tekrarlanan_istek_ikinci_hak_dusurmez(build: Build) -> None:
    with _client(build(messages_per_device=2)) as client:
        session_id, message_id = _open(client).json()["trial_session_id"], uuid.uuid4()

        answers = [_consume(client, session_id, message_id).json() for _ in range(3)]

    assert answers == [{"messages_remaining": 1}] * 3


def test_ayni_anda_gelen_iki_mesajdan_biri_gecer(client: TestClient, session_id: str) -> None:
    with ThreadPoolExecutor(8) as pool:
        statuses = list(pool.map(lambda _: _consume(client, session_id).status_code, range(8)))

    assert sorted(statuses) == [200] + [429] * 7


def test_ertesi_gun_hak_yenilenir(client: TestClient, database: Engine, session_id: str) -> None:
    _consume(client, session_id)
    with database.begin() as connection:
        day_before = trial_messages.c.created_at - timedelta(days=1)
        connection.execute(update(trial_messages).values(created_at=day_before))

    assert _consume(client, session_id).status_code == 200


def test_hata_veren_cevap_iki_kez_hak_dusmeden_yeniden_denenir(
    client: TestClient, session_id: str
) -> None:
    question = uuid.uuid4()
    _consume(client, session_id, question)

    retries = [_consume(client, session_id, retry_of=question).status_code for _ in range(3)]

    assert retries == [200, 200, 429]


def test_yeniden_deneme_cihazin_kalan_hakkini_dusurmez(build: Build) -> None:
    with _client(build(messages_per_device=2)) as client:
        session_id, question = _open(client).json()["trial_session_id"], uuid.uuid4()
        _consume(client, session_id, question)

        retries = [_consume(client, session_id, retry_of=question).json() for _ in range(2)]

        assert retries == [{"messages_remaining": 1}] * 2
        assert _consume(client, session_id).json() == {"messages_remaining": 0}


@pytest.mark.parametrize("limit", ["messages_per_ip", "daily_cap"])
def test_yeniden_deneme_ip_ve_toplam_sinirina_sayilir(build: Build, limit: str) -> None:
    limits = {"messages_per_ip": 100, "daily_cap": 100} | {limit: 2}
    with _client(build(**limits)) as client:
        session_id, question = _open(client).json()["trial_session_id"], uuid.uuid4()
        other = _open(client, device=LAPTOP).json()["trial_session_id"]
        _consume(client, session_id, question)

        assert _consume(client, session_id, retry_of=question).status_code == 200
        # İki mesajlık sınırı soru ve yeniden denemesi doldurdu.
        assert _code(_consume(client, session_id, retry_of=question)) == (429, "trial_exhausted")
        assert _code(_consume(client, other)) == (429, "trial_exhausted")


def test_ertesi_gunku_deneme_o_gune_sayilir(build: Build, database: Engine) -> None:
    with _client(build(messages_per_ip=1)) as client:
        session_id, question = _open(client).json()["trial_session_id"], uuid.uuid4()
        _consume(client, session_id, question)
        with database.begin() as connection:
            day_before = trial_messages.c.created_at - timedelta(days=1)
            connection.execute(update(trial_messages).values(created_at=day_before))

        assert _consume(client, session_id, retry_of=question).status_code == 200
        assert _code(_consume(client, session_id)) == (429, "trial_exhausted")


def test_hak_kullanmamis_mesaj_yeniden_denenemez(client: TestClient, session_id: str) -> None:
    other = _open(client, device=LAPTOP).json()["trial_session_id"]
    question = uuid.uuid4()
    _consume(client, other, question)

    assert _code(_consume(client, session_id, retry_of=uuid.uuid4())) == (404, "not_found")
    assert _code(_consume(client, session_id, retry_of=question)) == (404, "not_found")


def test_mesaj_kimligi_baska_oturumda_kullanilamaz(client: TestClient, session_id: str) -> None:
    message_id = uuid.uuid4()
    _consume(client, session_id, message_id)
    other = _open(client, device=LAPTOP).json()["trial_session_id"]

    assert _code(_consume(client, other, message_id)) == (409, "message_id_conflict")


def test_hesaba_baglanan_oturum_ucretsiz_mesaj_atamaz(
    client: TestClient, database: Engine, session_id: str
) -> None:
    user_id = uuid.uuid4()
    with database.begin() as connection:
        connection.execute(
            insert(users).values(id=user_id, keycloak_sub="kc-1", display_name="Ayşe")
        )
        connection.execute(
            update(trial_sessions).values(user_id=user_id, claimed_at=datetime.now(UTC))
        )

    assert _code(_consume(client, session_id)) == (409, "trial_session_claimed")
    found = client.get(
        f"/internal/trial-sessions/{session_id}", headers={"authorization": "Bearer chat"}
    ).json()
    assert (found["trial_session_id"], found["user_id"]) == (session_id, str(user_id))


def test_baglanmamis_oturumun_sahibi_bostur(client: TestClient, session_id: str) -> None:
    response = client.get(
        f"/internal/trial-sessions/{session_id}", headers={"authorization": "Bearer chat"}
    )

    assert response.json() == {
        "trial_session_id": session_id,
        "user_id": None,
        "claimed_at": None,
    }


def test_taninmayan_oturum_404_alir(client: TestClient) -> None:
    unknown = uuid.uuid4()

    assert _code(_consume(client, str(unknown))) == (404, "not_found")
    response = client.get(
        f"/internal/trial-sessions/{unknown}", headers={"authorization": "Bearer chat"}
    )
    assert _code(response) == (404, "not_found")


def test_deneme_kapatilinca_hak_kullanilamaz(
    build: Build, client: TestClient, session_id: str
) -> None:
    with _client(build(is_open=False)) as closed:
        assert _code(_consume(closed, session_id)) == (403, "trial_closed")


def test_ayar_degisince_servis_yeniden_baslamadan_gecerli_olur(
    client: TestClient, database: Engine, session_id: str
) -> None:
    with database.begin() as connection:
        connection.execute(update(trial_settings).values(is_open=False))
    assert _code(_consume(client, session_id)) == (403, "trial_closed")

    with database.begin() as connection:
        connection.execute(update(trial_settings).values(is_open=True, messages_per_device=5))
    assert _consume(client, session_id).json() == {"messages_remaining": 4}
