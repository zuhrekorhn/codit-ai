"""Yöneticinin iki adımlı girişi, gerçek Keycloak ile (ADR 0012).

İlk bölüm gündelik girişleri dener. İkinci bölüm, bu düzeni kurarken bulduğum ve ikinci adımı boşa
çıkaran yolları dener. Keycloak'ın hazır akışlarında bu yolların hepsi açıktı.

Testler kendi geçici Keycloak'ını açar, yereldekine dokunmaz. Açılış yarım dakika sürdüğü için
yalnızca istenince çalışırlar (tests/keycloak/README.md).
"""

import contextlib
import os
import subprocess
import uuid
from collections.abc import Iterator

import httpx2
import pytest
from keycloak_admin import Keycloak, reset_phone, unlock, update_login
from keycloak_server import (
    ADMIN,
    ADMIN_PASSWORD,
    INFRA,
    MEMBER,
    PASSWORD,
    Server,
    docker,
    free_port,
    image_of,
    load_realm,
    old_realm_file,
    realm_file,
    wait_until_ready,
)
from login_browser import LoginBrowser, claims_of, phone_code

pytestmark = pytest.mark.skipif(
    os.environ.get("KEYCLOAK_LOGIN_TESTS") != "1",
    reason="gerçek Keycloak ister, KEYCLOAK_LOGIN_TESTS=1 ile çalışır",
)
NEW_PASSWORD = "yeni-deneme-parolasi"


@pytest.fixture(scope="session")
def _containers() -> Iterator[Server]:
    name = f"codit-giris-denemesi-{uuid.uuid4().hex[:8]}"
    themes = [
        f"{INFRA / 'themes' / theme}:/opt/keycloak/themes/{theme}:ro"
        for theme in ("codit", "codit-admin")
    ]
    options = [option for theme in themes for option in ("-v", theme)]
    # Portu önceden seçmek gerekiyor, çünkü Keycloak kendi adresini açılırken öğreniyor.
    url = f"http://127.0.0.1:{free_port()}"
    keycloak_port = url.rsplit(":", 1)[1]
    try:
        docker(
            *("run", "-d", "--name", name, "-m", "1g", "-p", f"127.0.0.1:{keycloak_port}:8080"),
            *("-p", "127.0.0.1::8025", "-e", f"KC_HOSTNAME={url}"),
            *("-e", "KC_BOOTSTRAP_ADMIN_USERNAME=admin"),
            *("-e", f"KC_BOOTSTRAP_ADMIN_PASSWORD={ADMIN_PASSWORD}", *options),
            *(image_of("keycloak"), "start-dev"),
        )
        # Mailpit Keycloak'ın ağını paylaşır, Keycloak ona 127.0.0.1:1025'ten ulaşır.
        docker(
            *("run", "-d", "--name", f"{name}-posta", "--network", f"container:{name}"),
            image_of("mailpit"),
        )
        mail_url = f"http://{docker('port', name, '8025')}"
        wait_until_ready(f"{url}/realms/master")
        yield Server(url, mail_url, Keycloak(url, ADMIN_PASSWORD))
    finally:
        for container in (f"{name}-posta", name):
            # Açılış yarıda kaldıysa konteyner hiç oluşmamış olabilir.
            with contextlib.suppress(subprocess.CalledProcessError):
                docker("rm", "-f", container)


@pytest.fixture(scope="session", params=["dosyadan", "guncellenmis"])
def _realm(request: pytest.FixtureRequest, _containers: Server) -> Server:
    """Aynı denemeler iki realm'de: dosyadan ilk kez yüklenen ve betikle güncellenen eski realm."""
    server = Server(
        _containers.url, _containers.mail_url, Keycloak(_containers.url, ADMIN_PASSWORD)
    )
    if request.param == "dosyadan":
        load_realm(server, realm_file())
    else:
        load_realm(server, old_realm_file())
        update_login(server.admin, realm_file())
    return server


@pytest.fixture
def server(_realm: Server) -> Server:
    """Her test telefonsuz, kilitsiz ve parolası bilinen iki hesapla başlar."""
    for email in (ADMIN, MEMBER):
        path = f"/users/{_realm.user_id(email)}"
        for credential in _realm.admin.call("GET", f"{path}/credentials"):
            if credential["type"] == "otp":
                _realm.admin.call("DELETE", f"{path}/credentials/{credential['id']}")
        password = {"type": "password", "value": PASSWORD, "temporary": False}
        _realm.admin.call("PUT", f"{path}/reset-password", password)
        _realm.admin.call("DELETE", f"/attack-detection/brute-force{path}")
    return _realm


def _enter_password(server: Server, client_id: str, email: str) -> LoginBrowser:
    browser = server.browser()
    browser.open_login(client_id)
    browser.submit(username=email, password=PASSWORD)
    return browser


def _set_up_phone(server: Server) -> str:
    """Yönetici panele ilk kez girer ve telefonunu tanıtır. Telefondaki anahtarı döner."""
    browser = _enter_password(server, "codit-admin", ADMIN)
    secret = browser.phone_secret
    # Bir önceki kod kullanılır. Aynı kod ikinci kez geçmediği için testin sonraki girişi şimdiki
    # kodu kullanabilsin.
    browser.submit(totp=phone_code(secret, step=-1), userLabel="telefonum")
    assert browser.returned_to
    return secret


def _acr(browser: LoginBrowser) -> str:
    return str(claims_of(browser.tokens()["access_token"])["acr"])


def _open_reset_link(server: Server, email: str, client_id: str, **params: str) -> LoginBrowser:
    browser = server.browser()
    browser.open_login(client_id, **params)
    browser.open_forgot_password()
    browser.submit(username=email)
    browser.open(server.newest_mail_link())
    return browser


# Gündelik girişler


def test_yonetici_ilk_giriste_telefonunu_tanitir(server: Server) -> None:
    browser = _enter_password(server, "codit-admin", ADMIN)

    assert browser.asks_for("totpSecret")
    browser.submit(totp=phone_code(browser.phone_secret), userLabel="telefonum")
    tokens = browser.tokens()
    claims = claims_of(tokens["access_token"])
    assert claims["acr"] == "mfa"
    assert "admin" in claims["roles"]
    # Token 5 dakikada bir yenilenir, kodun girildiği bilgisi kaybolmamalı.
    assert claims_of(browser.refresh(tokens["refresh_token"])["access_token"])["acr"] == "mfa"


def test_yonetici_panele_her_giriste_kod_girer(server: Server) -> None:
    secret = _set_up_phone(server)

    browser = _enter_password(server, "codit-admin", ADMIN)

    assert browser.asks_for("otp")
    browser.submit(otp=phone_code(secret))
    assert _acr(browser) == "mfa"


@pytest.mark.parametrize("email", [ADMIN, MEMBER])
def test_sitede_kimseye_kod_sorulmaz(server: Server, email: str) -> None:
    _set_up_phone(server)

    browser = _enter_password(server, "codit-web", email)

    assert claims_of(browser.tokens()["access_token"])["roles"] == ["user"]
    # Oturumu açık olan kişi siteye sorulmadan girer.
    browser.open_login("codit-web")
    assert browser.returned_to


def test_yonetici_olmayan_panelde_telefon_tanitmaz(server: Server) -> None:
    browser = _enter_password(server, "codit-admin", MEMBER)

    claims = claims_of(browser.tokens()["access_token"])
    assert "admin" not in claims["roles"]


def test_uye_parolasini_kod_girmeden_sifirlar(server: Server) -> None:
    browser = _open_reset_link(server, MEMBER, "codit-web")

    browser.submit(**{"password-new": NEW_PASSWORD, "password-confirm": NEW_PASSWORD})

    assert browser.returned_to


def test_telefonu_silinen_yonetici_e_postayla_parola_koyup_yeniden_tanitir(server: Server) -> None:
    _set_up_phone(server)
    session = _enter_password(server, "codit-web", ADMIN)

    assert reset_phone(server.admin, ADMIN) == 1

    # Eski oturum kapanır, eski parola geçmez.
    session.open_login("codit-web")
    assert session.asks_for("password")
    assert _enter_password(server, "codit-admin", ADMIN).asks_for("password")
    reset = _open_reset_link(server, ADMIN, "codit-admin")
    reset.submit(**{"password-new": NEW_PASSWORD, "password-confirm": NEW_PASSWORD})
    login = server.browser()
    login.open_login("codit-admin")
    login.submit(username=ADMIN, password=NEW_PASSWORD)
    assert login.asks_for("totpSecret")


def test_yanlis_kod_hesabi_kilitler_ve_komut_acar(server: Server) -> None:
    secret = _set_up_phone(server)
    browser = _enter_password(server, "codit-admin", ADMIN)
    for _ in range(5):
        browser.submit(otp="000000")

    browser.submit(otp=phone_code(secret))
    assert browser.returned_to is None

    unlock(server.admin, ADMIN)
    browser = _enter_password(server, "codit-admin", ADMIN)
    browser.submit(otp=phone_code(secret))
    assert browser.returned_to


# İkinci adımı boşa çıkaran yollar


def test_siteye_girmis_yonetici_panele_sorulmadan_gecemez(server: Server) -> None:
    _set_up_phone(server)
    browser = _enter_password(server, "codit-web", ADMIN)

    # prompt=login adresten silinmiş gibi.
    browser.open_login("codit-admin")

    assert browser.asks_for("password")
    browser.submit(username=ADMIN, password=PASSWORD)
    assert browser.asks_for("otp")


def test_adreste_kademe_dusurulurse_tokenda_belli_olur(server: Server) -> None:
    _set_up_phone(server)
    browser = server.browser()
    browser.open_login("codit-admin", acr_values="password")
    browser.submit(username=ADMIN, password=PASSWORD)

    assert _acr(browser) == "password"


def test_acik_site_oturumundan_ikinci_telefon_eklenemez(server: Server) -> None:
    browser = _enter_password(server, "codit-web", ADMIN)
    _set_up_phone(server)

    browser.open_login("codit-web", kc_action="CONFIGURE_TOTP")

    assert browser.asks_for("otp")
    assert not browser.asks_for("totpSecret")


@pytest.mark.parametrize("client_id", ["codit-web", "codit-admin"])
@pytest.mark.parametrize("params", [{}, {"kc_action": "CONFIGURE_TOTP"}], ids=["duz", "telefonla"])
def test_e_postayi_ele_geciren_kendi_telefonunu_ekleyemez(
    server: Server, client_id: str, params: dict[str, str]
) -> None:
    """Sıfırlama bağlantısı parola formundan önce kodu sorar, parola da değişmez."""
    _set_up_phone(server)

    browser = _open_reset_link(server, ADMIN, client_id, **params)

    assert browser.asks_for("otp")
    assert not browser.asks_for("password-new")
    assert server.phones(ADMIN) == 1


def test_kurtarma_kodu_sayfasi_acilmaz(server: Server) -> None:
    browser = _enter_password(server, "codit-web", ADMIN)

    browser.open_login("codit-web", kc_action="CONFIGURE_RECOVERY_AUTHN_CODES")

    assert not browser.asks_for("generatedRecoveryAuthnCodes")


# Güncelleme betiği ve yerel betikler


def test_guncelleme_ikinci_kez_calisinca_bir_sey_kurmaz(server: Server) -> None:
    before = server.admin.call("GET", "/authentication/flows")

    assert update_login(server.admin, realm_file()) == []

    assert server.admin.call("GET", "/authentication/flows") == before


def test_guncelleme_yarim_kalmis_akisi_yeniden_kurar(server: Server) -> None:
    realm = realm_file()
    (flow,) = [f for f in realm["authenticationFlows"] if f["alias"] == "dev-token"]
    renamed = {**flow, "alias": "yarim", "id": "00000000-0000-4000-8000-000000000399"}
    realm["authenticationFlows"].append(renamed)
    half = {k: flow[k] for k in ("description", "providerId", "topLevel", "builtIn")}
    server.admin.call("POST", "/authentication/flows", {**half, "alias": "yarim"})

    assert update_login(server.admin, realm) == ["yarim"]


def test_guncelleme_kullanilan_farkli_akisa_dokunmaz(server: Server) -> None:
    realm = realm_file()
    (flow,) = [f for f in realm["authenticationFlows"] if f["alias"] == "panel-code"]
    flow["authenticationExecutions"].pop()

    with pytest.raises(SystemExit, match="panel-login"):
        update_login(server.admin, realm)


def test_yerel_betikler_telefonu_olan_yonetici_icin_token_alir(server: Server) -> None:
    _set_up_phone(server)

    response = httpx2.post(
        f"{server.url}/realms/codit/protocol/openid-connect/token",
        data={
            "grant_type": "password",
            "client_id": "codit-dev",
            "username": ADMIN,
            "password": PASSWORD,
        },
    )

    claims = claims_of(response.json()["access_token"])
    assert "admin" in claims["roles"]
    assert claims["acr"] == "mfa"
