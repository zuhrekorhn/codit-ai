"""Yerel dosya deposunun (SeaweedFS) kendine özel kurallarını dener (ADR 0016).

Bu testler yalnızca compose'daki depoya karşı koşar. test_storage.py'deki ortak testlerin
yanında hata kodlarına, iç portların JWT'sine ve açık port listesine bakar.
"""

import secrets
import subprocess
from collections.abc import Callable
from typing import TYPE_CHECKING

import pytest
from botocore.exceptions import ClientError

if TYPE_CHECKING:
    from conftest import Storage

# Konteynerin dinlediği portlar. Makineye yalnızca 8333 (S3) açık. "ağ" olanlara yalnızca storage
# ağındakiler ulaşır. Admin portları yalnızca konteynerin içinden açılır. SeaweedFS'in yeni bir
# sürümü varsayılan açık yeni bir parça getirirse bu liste değişir ve test kırılır.
EXPECTED_PORTS = {
    ("ağ", 8333),  # S3
    ("ağ", 18333),  # S3 gRPC
    ("ağ", 8888),  # filer
    ("ağ", 18888),  # filer gRPC
    ("ağ", 9333),  # master
    ("ağ", 19333),  # master gRPC
    ("ağ", 9340),  # volume
    ("ağ", 19340),  # volume gRPC
    ("içeri", 12535),  # admin
    ("içeri", 22535),  # admin gRPC
}

# Docker'ın kendi DNS'i, her konteynerde var.
DOCKER_DNS = "127.0.0.11"


def _code(error: ClientError) -> str:
    return str(error.response.get("Error", {}).get("Code", ""))


def _inside(container: str, *command: str) -> str:
    result = subprocess.run(  # noqa: S603 (argümanlar bu dosyadan gelir)
        ["docker", "exec", container, *command],  # noqa: S607 (docker PATH'ten bulunur)
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    return result.stdout


def test_yetkisiz_istekler_access_denied_alir(storage: "Storage") -> None:
    key = storage.key("gizli")
    storage.client.put_object(Bucket=storage.bucket, Key=key, Body=b"x")
    calls: dict[str, Callable[[], object]] = {
        "ACL ile yazma": lambda: storage.client.put_object(
            Bucket=storage.bucket, Key=storage.key("acl"), Body=b"x", ACL="public-read"
        ),
        "dosyanın ACL'si": lambda: storage.client.put_object_acl(
            Bucket=storage.bucket, Key=key, ACL="public-read"
        ),
        "bucket kuralı": lambda: storage.client.put_bucket_policy(
            Bucket=storage.bucket, Policy='{"Version": "2012-10-17", "Statement": []}'
        ),
        "bucket açma": lambda: storage.client.create_bucket(
            Bucket=f"codit-test-{secrets.token_hex(6)}"
        ),
        "bucket silme": lambda: storage.client.delete_bucket(Bucket=storage.bucket),
    }
    codes: dict[str, str] = {}
    for name, call in calls.items():
        try:
            call()
        except ClientError as error:
            codes[name] = _code(error)
        else:
            codes[name] = "kabul edildi"
    assert codes == dict.fromkeys(calls, "AccessDenied")


def test_yanlis_anahtar_imza_hatasi_alir(storage: "Storage") -> None:
    access_key = storage.settings.access_key
    assert access_key is not None
    wrong = storage.client_with(access_key.get_secret_value(), secrets.token_hex(24))
    with pytest.raises(ClientError) as error:
        wrong.list_objects_v2(Bucket=storage.bucket, Prefix=storage.prefix)
    assert _code(error.value) == "SignatureDoesNotMatch"


def test_filerin_http_yolu_imzasiz_istegi_reddeder(
    storage: "Storage", storage_container: str
) -> None:
    # S3'ün kimlik denetimi filer'da yok. JWT olmasaydı aynı ağdaki biri dosyayı buradan okuyup
    # silebilirdi.
    key = storage.key("filer")
    storage.client.put_object(Bucket=storage.bucket, Key=key, Body=b"gizli bayt")
    address = f"http://127.0.0.1:8888/buckets/{storage.bucket}/{key}"

    for method in ("GET", "DELETE"):
        status = _inside(
            storage_container,
            *("curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-X", method, address),
        )
        assert (method, status) == (method, "401")
    body = storage.client.get_object(Bucket=storage.bucket, Key=key)["Body"].read()
    assert body == b"gizli bayt"


def test_acik_portlar_beklenen_listeyle_ayni(storage_container: str) -> None:
    lines = _inside(storage_container, "netstat", "-tln").splitlines()
    # IPv6 açık makinede aynı port "0.0.0.0:8333" yerine ":::8333" diye görünür.
    listening = set()
    for line in lines:
        if not line.startswith("tcp"):
            continue
        host, _, port = line.split()[3].rpartition(":")
        if host == DOCKER_DNS:
            continue
        scope = "içeri" if host in {"127.0.0.1", "::1"} else "ağ"
        listening.add((scope, int(port)))
    assert listening == EXPECTED_PORTS


def test_depo_seaweed_kullanicisiyla_calisir(storage_container: str) -> None:
    processes = _inside(storage_container, "ps", "-o", "user,args").splitlines()
    weed = [line.split()[0] for line in processes if "/usr/bin/weed" in line]
    assert weed == ["seaweed"]
