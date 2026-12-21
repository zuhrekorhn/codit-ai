"""compose.yaml'daki dosya deposunun ayarlarını denetler (ADR 0016).

SeaweedFS'in filer, master, volume ve gRPC portlarının kimlik denetimi yok. Onları yalnızca
storage ağı koruyor. Bu testler o korumanın ve kapatılan parçaların compose'da yerinde
durduğuna bakar. Çalışan deponun davranışı test_storage.py ve test_storage_seaweedfs.py'de.
"""

import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILE = ROOT / "compose.yaml"
ENTRYPOINT = ROOT / "infra" / "storage" / "entrypoint.sh"

# storage ağına katılabilecek servisler. Başka bir servis eklenirse iç portlara kimliksiz
# ulaşabilir.
STORAGE_NETWORK_MEMBERS = {"storage", "media-jobs", "media-jobs-worker"}

DISABLED_PARTS = {
    "-master.telemetry=false",
    "-admin.ui=false",
    "-admin.allowInsecureBind=false",
    "-admin.port.legacy=0",
    "-webdav=false",
    "-mq.broker=false",
    "-s3.port.iceberg=0",
    "-s3.port.lance=0",
    "-vector=false",
    "-s3.iam=false",
    "-s3.autoCreateBucket=false",
}


def _services() -> dict[str, Any]:
    compose = yaml.safe_load(COMPOSE_FILE.read_text(encoding="utf-8"))
    services: dict[str, Any] = compose["services"]
    return services


def _storage() -> dict[str, Any]:
    storage: dict[str, Any] = _services()["storage"]
    return storage


def test_makineye_yalnizca_s3_portu_acilir() -> None:
    assert _storage()["ports"] == ["127.0.0.1:8333:8333"]


def test_storage_aginda_yalnizca_izin_verilen_servisler_var() -> None:
    members = {
        name
        for name, service in _services().items()
        if "storage" in (service.get("networks") or [])
    }
    assert members == STORAGE_NETWORK_MEMBERS
    assert _storage()["networks"] == ["storage"]


def test_kullanilmayan_parcalar_kapali() -> None:
    command = set(_storage()["command"])
    assert command >= DISABLED_PARTS
    assert command >= {"mini", "-bucket=media-files", "-s3.region=us-east-1"}


def test_admin_kimligi_acan_degiskenler_verilmez() -> None:
    environment = _storage()["environment"]
    assert not [name for name in environment if name.startswith("AWS_")]


def test_imaj_etiket_ve_digest_ile_sabit() -> None:
    image = _storage()["image"]
    assert re.fullmatch(r"chrislusf/seaweedfs:\d+\.\d+@sha256:[0-9a-f]{64}", image)


def test_saglik_kontrolu_imzali_istek_gonderir() -> None:
    test = _storage()["healthcheck"]["test"]
    assert test[test.index("-K") + 1] == "/run/seaweedfs/healthcheck.curl"
    assert test[-1] == "http://127.0.0.1:8333/media-files"
    script = ENTRYPOINT.read_text(encoding="utf-8")
    assert 'aws-sigv4 = "aws:amz:us-east-1:s3"' in script


def test_acilis_betigi_anahtarlari_korur() -> None:
    script = ENTRYPOINT.read_text(encoding="utf-8")
    lines = [line.strip() for line in script.splitlines()]
    assert "set -eu" in lines
    assert "umask 077" in lines
    # Okunamayan security.toml'u SeaweedFS sessizce atlayıp JWT'siz açılıyor.
    assert 'if ! su-exec seaweed test -r "$file"; then' in lines
    assert lines[-1] == 'exec /entrypoint.sh "$@"'
    assert not [line for line in lines if re.match(r"set -[a-z]*x", line)]
