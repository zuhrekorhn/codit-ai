"""Giriş sayfalarının teması: renkler arayüzle aynı mı, metinler doğru mu, Keycloak onu yüklüyor mu?

Keycloak, tema dosyasındaki bir yanlışta hata vermez, standart görünümüne döner. Bu yüzden
bağlantıları burada denetliyorum.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from account_service.domain.deletion import IDENTITY_KEPT_FOR

ROOT = Path(__file__).resolve().parents[2]
LOGIN = ROOT / "infra" / "keycloak" / "themes" / "codit" / "login"
CSS = LOGIN / "resources" / "css" / "codit.css"
EMAIL = LOGIN.parent / "email"
PANEL_LOGIN = ROOT / "infra" / "keycloak" / "themes" / "codit-admin" / "login"
GLOBALS = ROOT / "packages" / "ui" / "src" / "styles" / "globals.css"
DARK = "@media (prefers-color-scheme: dark)"


def _tokens(css: Path, *, dark: bool) -> dict[str, str]:
    """Dosyanın açık ya da koyu temadaki `:root` bloğunda yazan değerler."""
    text = css.read_text(encoding="utf-8")
    if dark:
        text = text[text.index(DARK + " {") :]
    block = re.search(r":root \{(.*?)\}", text, re.DOTALL)
    assert block is not None
    return dict(re.findall(r"(--[\w-]+): ([^;]+);", block[1]))


def _properties(path: Path) -> dict[str, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    pairs = [line.split("=", 1) for line in lines if line and not line.startswith("#")]
    assert len(pairs) == len({key for key, _ in pairs}), "Aynı anahtar iki kez yazılmış"
    return dict(pairs)


def _messages(login: Path = LOGIN) -> dict[str, str]:
    return _properties(login / "messages" / "messages_tr.properties")


def _realm() -> dict[str, Any]:
    path = ROOT / "infra/keycloak/realm/codit-realm.json"
    return dict(json.loads(path.read_text(encoding="utf-8")))


def _keycloak_volumes() -> list[str]:
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    return list(compose["services"]["keycloak"]["volumes"])


@pytest.mark.parametrize("dark", [False, True])
def test_renkler_arayuzle_ayni(dark: bool) -> None:
    ours = _tokens(CSS, dark=dark)
    web = _tokens(GLOBALS, dark=dark)

    assert ours
    assert ours == {name: web.get(name) for name in ours}


@pytest.mark.parametrize("dark", [False, True])
def test_logo_ana_renkte(dark: bool) -> None:
    light_part, dark_part = (LOGIN / "resources/img/logo.svg").read_text("utf-8").split(DARK)
    web = _tokens(GLOBALS, dark=dark)
    colors = re.findall(r"oklch\([^)]*\)", dark_part if dark else light_part)

    assert colors == [web["--primary"], web["--primary-foreground"]]


def test_realm_temayi_kullanir_ve_compose_onu_baglar() -> None:
    assert _realm()["loginTheme"] == "codit"
    assert "./infra/keycloak/themes/codit:/opt/keycloak/themes/codit:ro" in _keycloak_volumes()


def test_yalnizca_panel_kendi_temasini_kullanir() -> None:
    """Sitenin istemcisinde tema yazmaz, o realm'in temasını kullanır ve "Üye ol"u gösterir."""
    themes = {
        client["clientId"]: client["attributes"]["login_theme"]
        for client in _realm()["clients"]
        if "login_theme" in client.get("attributes", {})
    }

    assert themes == {"codit-admin": "codit-admin"}
    assert _realm()["registrationAllowed"] is True
    assert (
        "./infra/keycloak/themes/codit-admin:/opt/keycloak/themes/codit-admin:ro"
        in _keycloak_volumes()
    )


def test_panelin_temasi_sitenin_temasindan_turer() -> None:
    """styles üst temadakini eklemez, yerine geçer. Biri eksik kalırsa sayfa renksiz çıkar."""
    site = _properties(LOGIN / "theme.properties")
    panel = _properties(PANEL_LOGIN / "theme.properties")

    assert panel["parent"] == "codit"
    assert panel["styles"].split() == [*site["styles"].split(), "css/panel.css"]
    assert list(PANEL_LOGIN.rglob("*.ftl")) == []


def test_panelin_girisinde_uye_ol_bolumu_gizli() -> None:
    css = (PANEL_LOGIN / "resources/css/panel.css").read_text(encoding="utf-8")

    assert re.search(r"#kc-info:has\(#kc-registration\) \{\s*display: none;\s*\}", css)
    assert _messages(PANEL_LOGIN)["loginAccountTitle"] == "Yönetim paneline giriş"


def test_temanin_gosterdigi_dosyalar_var() -> None:
    theme = _properties(LOGIN / "theme.properties")

    # styles.css keycloak.v2'den gelir, bizde yoktur.
    assert theme["parent"] == "keycloak.v2"
    assert theme["styles"].split() == ["css/styles.css", "css/codit.css"]
    assert CSS.is_file()
    assert (LOGIN / "resources" / theme["favicons.svg"]).is_file()


@pytest.mark.parametrize(
    "key", ["accountDisabledMessage", "emailExistsMessage", "usernameExistsMessage"]
)
def test_silinen_hesabin_bekleme_suresi_dogru(key: str) -> None:
    assert f"{IDENTITY_KEPT_FOR.days} gün sonra" in _messages()[key]


@pytest.mark.parametrize("key", ["emailExistsMessage", "usernameExistsMessage"])
def test_uyeligi_yarim_kalan_kisi_nasil_tamamlayacagini_okur(key: str) -> None:
    """Parolası henüz yok, bu yüzden giriş yapamaz. Tek yolu parola sıfırlama bağlantısı."""
    messages = _messages()

    assert messages["doForgotPassword"] in messages[key]


def test_kilitlenen_hesap_yanlis_paroladan_ayirt_edilemez() -> None:
    """Farklı bir metin, dışarıdan birine o e-postayla bir hesap olduğunu söylerdi."""
    messages = _messages()

    assert messages["accountTemporarilyDisabledMessage"] == messages["invalidUserMessage"]
    assert messages["accountPermanentlyDisabledMessage"] == messages["invalidUserMessage"]
    assert messages["accountTemporarilyDisabledMessageTotp"] == messages["invalidTotpMessage"]
    assert messages["accountPermanentlyDisabledMessageTotp"] == messages["invalidTotpMessage"]


def test_panele_giremeyen_yonetici_nedenini_okur() -> None:
    messages = _messages(PANEL_LOGIN)

    assert "uygulamadaki kodu" in messages["configureTotpMessage"]
    assert "Önce siteden çıkış yap" in messages["differentUserAuthenticated"]


@pytest.mark.parametrize("login", [LOGIN, PANEL_LOGIN])
def test_metinlerde_tek_kesme_isareti_yok(login: Path) -> None:
    """Keycloak tek kesme işaretini ekrana basmaz ve ondan sonraki {0}'ı doldurmaz."""
    single = [key for key, text in _messages(login).items() if "'" in text.replace("''", "")]

    assert single == []


def test_realm_eposta_temasini_ve_gonderen_sunucuyu_secer() -> None:
    realm = _realm()

    assert realm["emailTheme"] == "codit"
    # Adresler ortama göre değişir, bu yüzden dosyada yazmaz.
    assert realm["smtpServer"] == {
        "host": "${KEYCLOAK_SMTP_HOST}",
        "port": "${KEYCLOAK_SMTP_PORT}",
        "from": "${KEYCLOAK_SMTP_FROM}",
        "fromDisplayName": "Codit AI",
        "auth": "${KEYCLOAK_SMTP_AUTH}",
        "user": "${KEYCLOAK_SMTP_USER}",
        "password": "${KEYCLOAK_SMTP_PASSWORD}",
        "ssl": "${KEYCLOAK_SMTP_SSL}",
        "starttls": "${KEYCLOAK_SMTP_STARTTLS}",
    }


def test_parola_degisince_diger_cihazlardan_cikis_kutusu_isaretli_gelir() -> None:
    template = (LOGIN / "password-commons.ftl").read_text(encoding="utf-8")

    assert re.search(r'name="logout-sessions".* value=true ', template)


def test_yerelde_epostalar_mailpite_gider_ve_disaridan_okunamaz() -> None:
    services = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))["services"]

    # Ayar verilmezse Mailpit kullanılır, sunucuda gerçek sağlayıcının adresi verilir.
    assert services["keycloak"]["environment"]["KEYCLOAK_SMTP_HOST"] == (
        "${KEYCLOAK_SMTP_HOST:-mailpit}"
    )
    # E-postalarda parola sıfırlama bağlantısı var.
    assert services["mailpit"]["ports"] == ["127.0.0.1:8025:8025"]


@pytest.mark.parametrize("mail", ["passwordReset", "emailVerification"])
def test_eposta_metinlerinde_baglanti_ve_sure_yazar(mail: str) -> None:
    texts = _messages(EMAIL)

    assert texts[f"{mail}Subject"]
    for name in (f"{mail}Body", f"{mail}BodyHtml"):
        assert "{0}" in texts[name]
        assert "{3}" in texts[name]
    # Tek tırnak MessageFormat'ta özel işaret, sonrasındaki yer tutucular dolmaz.
    assert not [name for name, text in texts.items() if "'" in text]
