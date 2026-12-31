"""scripts/keycloak_admin.py'nin ayarları okuyan parçaları. Kalanı tests/keycloak'ta denenir."""

import json
import subprocess
from typing import Any

import keycloak_admin
import pytest


def _compose_answers(monkeypatch: pytest.MonkeyPatch, code: int, output: str) -> None:
    def run(command: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, code, stdout=output, stderr="WEB_URL yok")

    monkeypatch.setattr(subprocess, "run", run)


def test_ayarlar_konteynere_verilen_degerlerden_okunur(monkeypatch: pytest.MonkeyPatch) -> None:
    # compose bu çıktıda $ işaretini iki kez yazar.
    environment = {"WEB_URL": "https://site.test", "KEYCLOAK_SMTP_PASSWORD": "a$$b", "BOS": None}
    output = json.dumps({"services": {"keycloak": {"environment": environment}}})
    _compose_answers(monkeypatch, 0, output)

    assert keycloak_admin.container_settings() == {
        "WEB_URL": "https://site.test",
        "KEYCLOAK_SMTP_PASSWORD": "a$b",
        "BOS": "",
    }


def test_eksik_ayarda_nedeni_soyleyip_durur(monkeypatch: pytest.MonkeyPatch) -> None:
    _compose_answers(monkeypatch, 1, "")

    with pytest.raises(SystemExit, match="WEB_URL yok"):
        keycloak_admin.container_settings()


def test_dosyadaki_yer_tutucular_doldurulur() -> None:
    realm = {
        "smtpServer": {"password": "${SIFRE}"},
        "clients": [{"redirectUris": ["${WEB_URL}/auth/callback"]}],
        "displayName": "${username}",
        "adminEventsEnabled": True,
    }

    filled = keycloak_admin.fill(realm, {"SIFRE": 'a"b\\c${WEB_URL}', "WEB_URL": "https://x.test"})

    assert filled == {
        # Paroladaki hiçbir işaret özel sayılmaz.
        "smtpServer": {"password": 'a"b\\c${WEB_URL}'},
        "clients": [{"redirectUris": ["https://x.test/auth/callback"]}],
        # Küçük harfli olanlar Keycloak'ın kendi metinleri.
        "displayName": "${username}",
        "adminEventsEnabled": True,
    }


def test_degeri_olmayan_yer_tutucuda_durur() -> None:
    with pytest.raises(SystemExit, match="WEB_URL"):
        keycloak_admin.fill({"baseUrl": "${WEB_URL}/"}, {})
