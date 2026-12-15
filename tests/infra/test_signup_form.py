"""Kayıt formundaki onay kutuları (ADR 0013): doğru metinler, doğru sürüm, boş gelen kutular.

Formun ayarı Keycloak'ın realm dosyasında, sorulan sürümler compose.yaml'da durur. Biri
değişip diğeri unutulursa yeni üye, onayladığı metni bir de onay ekranında görür.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
LOGIN = ROOT / "infra" / "keycloak" / "themes" / "codit" / "login"
# Formda sorulan metinler ve zorunlu olup olmadıkları. Kampanya izni "İzinlerim" ekranındadır.
ASKED = {"terms": True, "privacy_notice": True, "product_improvement": False}


def _realm() -> dict[str, Any]:
    path = ROOT / "infra" / "keycloak" / "realm" / "codit-realm.json"
    return dict(json.loads(path.read_text(encoding="utf-8")))


def _boxes() -> dict[str, dict[str, Any]]:
    (provider,) = _realm()["components"]["org.keycloak.userprofile.UserProfileProvider"]
    profile = json.loads(provider["config"]["kc.user.profile.config"][0])
    return {
        attribute["name"].removeprefix("signup_"): attribute
        for attribute in profile["attributes"]
        if attribute["name"].startswith("signup_")
    }


def _asked_versions(setting: str) -> dict[str, str]:
    compose = yaml.safe_load((ROOT / "compose.yaml").read_text(encoding="utf-8"))
    value: str = compose["services"]["account"]["environment"][setting]
    return dict(item.split(":") for item in value.split(","))


def test_formda_uc_metin_sorulur_zorunlu_olanlar_bos_birakilamaz() -> None:
    one = {"min": "1", "max": "1"}
    boxes = _boxes()

    assert {name: box["validations"].get("multivalued") == one for name, box in boxes.items()} == (
        ASKED
    )
    # Keycloak'ın "required" ayarı, işaretlenmiş kutuyu da boş sayıp üye olmayı engelliyor.
    assert not any("required" in box for box in boxes.values())
    assert set(_asked_versions("REQUIRED_CONSENTS")) == {name for name in ASKED if ASKED[name]}


@pytest.mark.parametrize("name", ASKED)
def test_kutu_guncel_surumu_gosterir_ve_bos_gelir(name: str) -> None:
    box = _boxes()[name]
    setting = "REQUIRED_CONSENTS" if ASKED[name] else "OPTIONAL_CONSENTS"
    version = _asked_versions(setting)[name]

    assert box["validations"]["options"] == {"options": [version]}
    assert list(box["annotations"]["inputOptionLabels"]) == [version]
    assert "defaultValue" not in box


@pytest.mark.parametrize("name", ASKED)
def test_baglanti_kutudaki_surumun_metnini_acar(name: str) -> None:
    box = _boxes()[name]
    (version,) = box["validations"]["options"]["options"]
    slugs = (ROOT / "apps/web/lib/legal.ts").read_text(encoding="utf-8")
    slug = re.search(rf'  {name}: "([\w-]+)"', slugs)
    assert slug is not None
    (client,) = [c for c in _realm()["clients"] if c["clientId"] == "codit-web"]

    link = box["annotations"]["inputHelperTextAfter"]

    assert f'href="{client["baseUrl"]}yasal/{slug[1]}/{version}" target="_blank"' in link
    assert (ROOT / "apps" / "web" / "legal" / name / f"{version}.md").is_file()


@pytest.mark.parametrize("name", ASKED)
def test_kutunun_cumlesi_onay_ekranindakiyle_ayni(name: str) -> None:
    ((_, label),) = _boxes()[name]["annotations"]["inputOptionLabels"].items()
    messages = (LOGIN / "messages" / "messages_tr.properties").read_text(encoding="utf-8")
    page = (ROOT / "apps/web/app/consent.tsx").read_text(encoding="utf-8")

    text = re.search(rf"^{label[2:-1]}=(.+)$", messages, re.MULTILINE)
    statement = re.search(rf'  {name}: {{\s+statement: "([^"]+)"', page)

    assert text is not None
    assert statement is not None
    assert text[1].removesuffix(" (isteğe bağlı)") == statement[1]
    assert text[1].endswith("(isteğe bağlı)") is not ASKED[name]


def test_accountun_guncellemesi_kutulara_takilmaz() -> None:
    """Yönetim bu alanlara yazabilseydi Keycloak, kutuları hiç görmemiş eski bir kullanıcının
    her güncellemesini 400 ile reddederdi. account da kimlikleri ve onayları yazamazdı."""
    for box in _boxes().values():
        assert box["permissions"] == {"view": ["admin", "user"], "edit": ["user"]}


def test_eski_kullaniciya_giriste_kutular_sorulmaz() -> None:
    """VERIFY_PROFILE açık olsaydı Keycloak, kutuları boş olan herkesi girişte durdururdu."""
    actions = {action["alias"]: action["enabled"] for action in _realm()["requiredActions"]}

    assert actions["VERIFY_PROFILE"] is False
    assert actions["UPDATE_PASSWORD"] is True
