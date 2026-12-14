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


def _messages() -> dict[str, str]:
    return _properties(LOGIN / "messages" / "messages_tr.properties")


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
    realm: dict[str, Any] = json.loads(
        (ROOT / "infra/keycloak/realm/codit-realm.json").read_text(encoding="utf-8")
    )
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))

    assert realm["loginTheme"] == "codit"
    assert (
        "./infra/keycloak/themes/codit:/opt/keycloak/themes/codit:ro"
        in compose["services"]["keycloak"]["volumes"]
    )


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


def test_kilitlenen_hesap_yanlis_paroladan_ayirt_edilemez() -> None:
    """Farklı bir metin, dışarıdan birine o e-postayla bir hesap olduğunu söylerdi."""
    messages = _messages()

    assert messages["accountTemporarilyDisabledMessage"] == messages["invalidUserMessage"]
    assert messages["accountPermanentlyDisabledMessage"] == messages["invalidUserMessage"]


def test_metinlerde_tek_kesme_isareti_yok() -> None:
    """Keycloak tek kesme işaretini ekrana basmaz ve ondan sonraki {0}'ı doldurmaz."""
    single = [key for key, text in _messages().items() if "'" in text.replace("''", "")]

    assert single == []
