"""Keycloak realm dosyası: yöneticinin iki adımlı girişi (ADR 0012).

Panele giren yönetici paroladan sonra telefonundaki kodu da girer. Siteye normal girişte kod
sorulmaz. Aşağıdaki kurallardan biri bozulursa parolayı ya da e-postayı ele geçiren biri
yöneticinin hesabına kendi telefonunu ekleyebilir.
"""

import json
from pathlib import Path
from typing import Any

import pytest

REALM = Path(__file__).resolve().parents[2] / "infra" / "keycloak" / "realm" / "codit-realm.json"
LEVEL = "conditional-level-of-authentication"
PASSWORD_LEVEL = {"loa-condition-level": "1", "loa-max-age": "0"}
CODE_LEVEL = {"loa-condition-level": "2", "loa-max-age": "0"}


def _realm() -> dict[str, Any]:
    return dict(json.loads(REALM.read_text(encoding="utf-8")))


def _client(client_id: str) -> dict[str, Any]:
    (client,) = [c for c in _realm()["clients"] if c["clientId"] == client_id]
    return dict(client)


def _steps(alias: str) -> list[tuple[str, str]]:
    """Akışın adımları sırasıyla: (adım ya da alt akış, gerekliliği)."""
    (flow,) = [f for f in _realm()["authenticationFlows"] if f["alias"] == alias]
    executions = flow["authenticationExecutions"]
    assert [e["priority"] for e in executions] == sorted({e["priority"] for e in executions})
    return [(e.get("authenticator") or e["flowAlias"], e["requirement"]) for e in executions]


def _config(alias: str, authenticator: str) -> dict[str, str]:
    realm = _realm()
    (flow,) = [f for f in realm["authenticationFlows"] if f["alias"] == alias]
    (name,) = [
        e["authenticatorConfig"]
        for e in flow["authenticationExecutions"]
        if e.get("authenticator") == authenticator
    ]
    (config,) = [c["config"] for c in realm["authenticatorConfig"] if c["alias"] == name]
    return dict(config)


def _bound_flow(client_id: str, kind: str) -> str:
    flow_id = _client(client_id)["authenticationFlowBindingOverrides"][kind]
    (alias,) = [f["alias"] for f in _realm()["authenticationFlows"] if f["id"] == flow_id]
    return str(alias)


def test_panel_her_giriste_parolayi_ve_yoneticiye_kodu_sorar() -> None:
    """Akışta çerez adımı yok. Olsaydı siteye girmiş yönetici panele sorulmadan geçerdi."""
    assert _bound_flow("codit-admin", "browser") == "panel-login"
    assert _steps("panel-login") == [
        ("panel-password", "CONDITIONAL"),
        ("panel-code", "CONDITIONAL"),
    ]
    assert _steps("panel-password") == [
        (LEVEL, "REQUIRED"),
        ("auth-username-password-form", "REQUIRED"),
    ]
    assert _steps("panel-code") == [
        (LEVEL, "REQUIRED"),
        ("conditional-user-role", "REQUIRED"),
        ("auth-otp-form", "REQUIRED"),
    ]
    assert _config("panel-password", LEVEL) == PASSWORD_LEVEL
    assert _config("panel-code", LEVEL) == CODE_LEVEL
    assert _config("panel-code", "conditional-user-role") == {
        "condUserRole": "admin",
        "negate": "false",
    }


def test_panelin_tokeninda_kodun_girildigi_yazar() -> None:
    client = _client("codit-admin")

    assert json.loads(client["attributes"]["acr.loa.map"]) == {"password": 1, "mfa": 2}
    assert client["attributes"]["default.acr.values"] == "mfa"
    assert "acr" in client["defaultClientScopes"]


def test_sitede_kod_yalnizca_telefon_eklerken_sorulur() -> None:
    """Site girişi 1. kademeyi ister, telefon eklemek 2. kademeyi. Telefonu olandan kod istenir."""
    assert _realm()["browserFlow"] == "site-login"
    assert _steps("site-login") == [("auth-cookie", "ALTERNATIVE"), ("site-forms", "ALTERNATIVE")]
    assert _steps("site-forms") == [("site-password", "CONDITIONAL"), ("site-code", "CONDITIONAL")]
    assert _steps("site-password") == [
        (LEVEL, "REQUIRED"),
        ("auth-username-password-form", "REQUIRED"),
    ]
    assert _steps("site-code") == [
        (LEVEL, "REQUIRED"),
        ("conditional-user-configured", "REQUIRED"),
        ("auth-otp-form", "REQUIRED"),
    ]
    assert _config("site-code", LEVEL) == CODE_LEVEL
    # Parola kademesi oturumla birlikte biter. Kısa olsaydı üye 30 gün dolmadan parola girerdi.
    assert _config("site-password", LEVEL) == {
        "loa-condition-level": "1",
        "loa-max-age": str(_realm()["ssoSessionMaxLifespan"]),
    }


def test_telefonu_olan_kisi_parolasini_kod_girmeden_sifirlayamaz() -> None:
    """Keycloak'ın hazır akışı sıfırlamadan sonra yeni telefon ekletiyor. Yönetici e-postasını
    kaptırınca ikinci adım işe yaramazdı."""
    assert _realm()["resetCredentialsFlow"] == "password-reset"
    assert _steps("password-reset") == [
        ("reset-credentials-choose-user", "REQUIRED"),
        ("reset-credential-email", "REQUIRED"),
        ("reset-password", "REQUIRED"),
        ("password-reset-code", "CONDITIONAL"),
    ]
    assert _steps("password-reset-code") == [
        ("conditional-user-configured", "REQUIRED"),
        ("auth-otp-form", "REQUIRED"),
    ]


def test_yalnizca_bilinen_hesap_islemleri_acik() -> None:
    """Kurtarma kodları açılırsa parolayı bilen biri kod girmeden kendine kod listesi alır."""
    enabled = {a["alias"] for a in _realm()["requiredActions"] if a["enabled"]}

    assert enabled == {"UPDATE_PROFILE", "VERIFY_EMAIL", "UPDATE_PASSWORD", "CONFIGURE_TOTP"}


def test_telefon_uygulamalarinin_destekledigi_kod_kurali() -> None:
    realm = _realm()

    assert realm["otpPolicyType"] == "totp"
    assert realm["otpPolicyAlgorithm"] == "HmacSHA1"
    assert realm["otpPolicyDigits"] == 6
    assert realm["otpPolicyPeriod"] == 30
    # Bir önceki ve bir sonraki kod da geçer. Aynı kod ikinci kez kullanılamaz.
    assert realm["otpPolicyLookAheadWindow"] == 1
    assert realm["otpPolicyCodeReusable"] is False


def test_yerel_betiklerin_istemcisi_kod_sormaz() -> None:
    """codit-dev yalnızca yerelde açık. Betikler telefon koduna ulaşamaz."""
    assert _client("codit-dev")["enabled"] == "${KEYCLOAK_DEV_CLIENT_ENABLED}"
    assert _bound_flow("codit-dev", "direct_grant") == "dev-token"
    # Betikler yönetici uçlarını deneyebilsin diye token'a kod girilmiş gibi yazılır.
    assert json.loads(_client("codit-dev")["attributes"]["acr.loa.map"]) == {"mfa": 1}
    assert _steps("dev-token") == [
        ("direct-grant-validate-username", "REQUIRED"),
        ("direct-grant-validate-password", "REQUIRED"),
    ]


@pytest.mark.parametrize("client_id", ["codit-web", "chat", "media-jobs", "account-service"])
def test_diger_istemciler_kendi_akisini_getirmez(client_id: str) -> None:
    assert "authenticationFlowBindingOverrides" not in _client(client_id)
