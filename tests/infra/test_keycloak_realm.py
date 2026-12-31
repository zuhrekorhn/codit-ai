"""Keycloak realm dosyası: istemcilerin yetkileri, arayüzün girişi ve oturum süreleri.

Arayüzün istemcisi ve oturum süreleri ADR 0012'de anlatılıyor. Servislerin birbirini
çağırırken kullandığı istemciler contracts/openapi/README.md'deki 5. bölüme uymalı.
Token'da çağıranın adı (azp) yazar ve hedef (aud) codit-api olur.
"""

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from account_service.domain.deletion import IDENTITY_KEPT_FOR

REALM = Path(__file__).resolve().parents[2] / "infra" / "keycloak" / "realm" / "codit-realm.json"
# Diğer servisleri çağıran istemciler. Adı servisin adıdır, token'ı bizim servislerde geçer.
SERVICE_CLIENTS = ["chat", "media-jobs"]
# Yalnızca Keycloak'ın yönetim API'sini çağıran istemci ve sırrının ortam değişkeni.
ADMIN_CLIENTS = {"account-service": "KEYCLOAK_ACCOUNT_CLIENT_SECRET"}
# Kullanıcının giriş yaptığı iki arayüz: site ve yönetim paneli.
LOGIN_CLIENTS = ["codit-web", "codit-admin"]


def _realm() -> dict[str, Any]:
    return dict(json.loads(REALM.read_text(encoding="utf-8")))


def _client(client_id: str) -> dict[str, Any]:
    (client,) = [c for c in _realm()["clients"] if c["clientId"] == client_id]
    return dict(client)


@pytest.mark.parametrize("client_id", [*SERVICE_CLIENTS, *ADMIN_CLIENTS])
def test_servis_istemcisi_yalnizca_client_credentials_ile_token_alir(client_id: str) -> None:
    client = _client(client_id)

    assert client["publicClient"] is False
    assert client["serviceAccountsEnabled"] is True
    assert client["standardFlowEnabled"] is False
    assert client["directAccessGrantsEnabled"] is False
    assert client["implicitFlowEnabled"] is False


@pytest.mark.parametrize("client_id", SERVICE_CLIENTS)
def test_servis_istemcisinin_sirri_dosyada_yazmaz(client_id: str) -> None:
    secret = _client(client_id)["secret"]

    assert secret == f"${{KEYCLOAK_{client_id.upper().replace('-', '_')}_CLIENT_SECRET}}"


@pytest.mark.parametrize("client_id", SERVICE_CLIENTS)
def test_servis_tokeninin_hedefi_codit_api(client_id: str) -> None:
    mappers = _client(client_id)["protocolMappers"]
    audiences = [
        m["config"]["included.custom.audience"]
        for m in mappers
        if m["protocolMapper"] == "oidc-audience-mapper"
    ]

    assert audiences == ["codit-api"]


def _claims(client_id: str) -> set[str]:
    mappers = _client(client_id).get("protocolMappers", [])
    return {m["config"]["claim.name"] for m in mappers if "claim.name" in m["config"]}


def test_roles_yalnizca_kullanici_tokeninda_bulunur() -> None:
    """Servisler kullanıcı token'ını servis token'ından roles ile ayırır (codit_platform.auth)."""
    for client_id in (*LOGIN_CLIENTS, "codit-dev"):
        assert {"uid", "wids", "roles", "consents"} <= _claims(client_id)
    for client_id in SERVICE_CLIENTS:
        assert _claims(client_id).isdisjoint({"uid", "wids", "roles", "consents"})


@pytest.mark.parametrize(("client_id", "secret"), ADMIN_CLIENTS.items())
def test_yonetim_istemcisinin_yetkileri_sinirli(client_id: str, secret: str) -> None:
    realm = _realm()
    client = _client(client_id)
    (account,) = [u for u in realm["users"] if u.get("serviceAccountClientId") == client_id]

    assert client["secret"] == f"${{{secret}}}"
    assert client["fullScopeAllowed"] is False
    # view-realm yalnızca okur, yöneticileri listelemek için gerekir (ADR 0012).
    roles = ["manage-users", "view-realm"]
    assert account["clientRoles"] == {"realm-management": roles}
    assert realm["clientScopeMappings"] == {
        "realm-management": [{"client": client_id, "roles": roles}]
    }
    assert "realmRoles" not in account
    # Hedefi codit-api değil, bu yüzden token'ı bizim servislerde geçmez.
    assert _claims(client_id) == set()
    assert "protocolMappers" not in client
    assert "kc-admin-api" in client["defaultClientScopes"]


@pytest.mark.parametrize("name", ["uid", "wids", "consents"])
def test_kullanici_accountun_yazdigi_alanlari_goremez_ve_degistiremez(name: str) -> None:
    (provider,) = _realm()["components"]["org.keycloak.userprofile.UserProfileProvider"]
    profile = json.loads(provider["config"]["kc.user.profile.config"][0])
    (attribute,) = [a for a in profile["attributes"] if a["name"] == name]

    assert attribute["permissions"] == {"view": ["admin"], "edit": ["admin"]}


def test_realm_dosyasinda_gercek_kullanici_yok() -> None:
    realm = _realm()

    assert all("serviceAccountClientId" in user for user in realm["users"])


@pytest.mark.parametrize(
    ("client_id", "secret"),
    [
        ("codit-web", "${KEYCLOAK_WEB_CLIENT_SECRET}"),
        ("codit-admin", "${KEYCLOAK_PANEL_CLIENT_SECRET}"),
    ],
)
def test_arayuz_istemcisi_sirla_ve_pkce_ile_giris_yapar(client_id: str, secret: str) -> None:
    client = _client(client_id)

    assert client["publicClient"] is False
    assert client["secret"] == secret
    assert client["attributes"]["pkce.code.challenge.method"] == "S256"
    # Parolayla doğrudan token almak ve kullanıcısız servis token'ı bu istemcide kapalı.
    assert client["directAccessGrantsEnabled"] is False
    assert client["implicitFlowEnabled"] is False
    assert client["serviceAccountsEnabled"] is False


@pytest.mark.parametrize(
    ("client_id", "url"),
    [("codit-web", "${WEB_URL}"), ("codit-admin", "${ADMIN_URL}")],
)
def test_giris_yalnizca_tek_bir_adrese_doner(client_id: str, url: str) -> None:
    """Yıldızlı bir adres, giriş kodunun sitedeki başka bir sayfaya gitmesine izin verirdi."""
    client = _client(client_id)

    assert client["redirectUris"] == [f"{url}/auth/callback"]
    assert client["baseUrl"] == f"{url}/"
    # Keycloak'a tarayıcı değil arayüzün sunucusu istek atar, CORS izni gerekmez.
    assert client["webOrigins"] == []


def test_sitenin_tokeninda_yalnizca_user_rolu_bulunur() -> None:
    """Admin siteye girince token'ında admin rolü olsaydı, panelin parolası atlanabilirdi.

    Sitenin kapısı (/api/v1) her adresi servislere iletiyor, servisler de yalnızca role bakıyor.
    """
    mappings = [m["roles"] for m in _realm()["scopeMappings"] if m["client"] == "codit-web"]

    assert _client("codit-web")["fullScopeAllowed"] is False
    assert mappings == [["user"]]


def test_panelin_tokeninda_admin_rolu_bulunur() -> None:
    assert _client("codit-admin").get("fullScopeAllowed", True) is True


def test_panel_oturumu_1_saat_bos_kalinca_ya_da_12_saatte_biter() -> None:
    attributes = _client("codit-admin")["attributes"]

    assert attributes["client.session.idle.timeout"] == "3600"
    assert attributes["client.session.max.lifespan"] == "43200"


def test_oturum_7_gun_bos_kalinca_ya_da_30_gunde_biter() -> None:
    realm = _realm()

    assert realm["ssoSessionIdleTimeout"] == 604_800
    assert realm["ssoSessionMaxLifespan"] == 2_592_000
    # Açılırsa iki sekme aynı anda yenileyince kullanıcı dışarı atılabilir (ADR 0012).
    assert realm["revokeRefreshToken"] is False


def test_realm_dosyasinda_hicbir_ortamin_adresi_yazmaz() -> None:
    """Sunucunun adresi yerelinkinden farklı. Dosyada kalan yerel adres canlıda girişi bozar."""
    text = REALM.read_text(encoding="utf-8")

    assert "localhost" not in text
    assert "127.0.0.1" not in text


def test_yonetici_islemleri_ayrintisiyla_20_gun_saklanir() -> None:
    """Kayıtta üyenin e-postası da olur. Silinen hesabın 25 günlük sözünden önce silinmeli."""
    realm = _realm()

    assert realm["adminEventsEnabled"] is True
    # Ayrıntı olmasaydı yetkinin verildiği görünür, hangi yetki olduğu görünmezdi.
    assert realm["adminEventsDetailsEnabled"] is True
    assert realm["attributes"]["adminEventsExpiration"] == "1728000"
    assert timedelta(seconds=1_728_000) < IDENTITY_KEPT_FOR


def test_giris_sayfasi_turkce() -> None:
    realm = _realm()

    assert realm["internationalizationEnabled"] is True
    assert realm["supportedLocales"] == ["tr"]
    assert realm["defaultLocale"] == "tr"


def test_epostasini_dogrulamayan_uye_giremez() -> None:
    """Hoş geldin kredisi üyenin ilk isteğinde yazılır. Doğrulamayan token da kredi de almaz."""
    realm = _realm()
    (action,) = [a for a in realm["requiredActions"] if a["alias"] == "VERIFY_EMAIL"]

    assert realm["verifyEmail"] is True
    assert action["enabled"] is True


def test_dogrulama_baglantisi_bir_gun_parola_baglantisi_on_bes_dakika_gecerli() -> None:
    realm = _realm()

    assert realm["attributes"]["actionTokenGeneratedByUserLifespan.verify-email"] == "86400"
    assert realm["actionTokenGeneratedByUserLifespan"] == 900


def test_epostasini_bekleyen_uyenin_sayfasi_erken_dolmaz() -> None:
    """Keycloak'ın varsayılanı 5 dakika. Süre dolunca giriş sayfası açılır, yeni üyenin ise parolası
    henüz yoktur."""
    assert _realm()["accessCodeLifespanUserAction"] == 1800
