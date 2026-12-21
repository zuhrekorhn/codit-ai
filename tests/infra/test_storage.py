"""Dosya deposunun erişim kuralını çalışan depoya karşı dener (ADR 0016).

Testler yalnızca S3'ün ortak davranışına bakar, hata kodlarına bakmaz. Böylece aynı dosya canlı
için aday bir depoya karşı da koşar: adres ve anahtarlar MEDIA_JOBS_STORAGE_* ortam
değişkenlerinden gelir. SeaweedFS'e özel denetimler test_storage_seaweedfs.py'de.

Asıl kanıt her zaman nesnenin kendisi: reddedilen bir istekten sonra nesne hâlâ yerinde mi,
anonim olarak okunabiliyor mu?
"""

import contextlib
import json
import secrets
from typing import TYPE_CHECKING

import pytest
from botocore.exceptions import ClientError

if TYPE_CHECKING:
    from conftest import Storage


def _status(error: ClientError) -> int:
    return int(error.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0))


def _exists(storage: "Storage", key: str) -> bool:
    try:
        storage.client.head_object(Bucket=storage.bucket, Key=key)
    except ClientError as error:
        if _status(error) == 404:
            return False
        raise
    return True


def _put(storage: "Storage", name: str, body: bytes = b"gizli bayt") -> str:
    key = storage.key(name)
    storage.client.put_object(Bucket=storage.bucket, Key=key, Body=body)
    return key


def _assert_not_public(storage: "Storage", key: str) -> None:
    anonymous = storage.client_with(None, None)
    with pytest.raises(ClientError):
        anonymous.get_object(Bucket=storage.bucket, Key=key)


def test_dosya_yazilir_okunur_ve_silinir(storage: "Storage") -> None:
    body = secrets.token_bytes(2 * 1024 * 1024)
    key = _put(storage, "dosya", body)

    head = storage.client.head_object(Bucket=storage.bucket, Key=key)
    assert head["ContentLength"] == len(body)
    read = storage.client.get_object(Bucket=storage.bucket, Key=key)["Body"].read()
    assert read == body

    storage.client.delete_object(Bucket=storage.bucket, Key=key)
    assert not _exists(storage, key)


def test_olmayan_dosya_404_alir_ve_silmesi_basarili_sayilir(storage: "Storage") -> None:
    key = storage.key("hic-yazilmadi")
    assert not _exists(storage, key)
    # Silme tekrarlanabilir olmalı. Silme işi yarıda kalırsa bir sonraki tur aynı isteği atar.
    storage.client.delete_object(Bucket=storage.bucket, Key=key)


def test_anonim_istek_dosyayi_okuyamaz_listeleyemez(storage: "Storage") -> None:
    key = _put(storage, "gizli")
    anonymous = storage.client_with(None, None)

    _assert_not_public(storage, key)
    with pytest.raises(ClientError):
        anonymous.list_objects_v2(Bucket=storage.bucket, Prefix=storage.prefix)


def test_anonim_istek_dosya_yazamaz_ve_silemez(storage: "Storage") -> None:
    key = _put(storage, "duruyor")
    anonymous = storage.client_with(None, None)

    with pytest.raises(ClientError):
        anonymous.put_object(Bucket=storage.bucket, Key=storage.key("yeni"), Body=b"x")
    assert not _exists(storage, storage.key("yeni"))

    with pytest.raises(ClientError):
        anonymous.delete_object(Bucket=storage.bucket, Key=key)
    assert _exists(storage, key)


def test_yanlis_anahtar_reddedilir(storage: "Storage") -> None:
    key = _put(storage, "gizli")
    access_key = storage.settings.access_key
    assert access_key is not None
    wrong = storage.client_with(access_key.get_secret_value(), secrets.token_hex(24))

    with pytest.raises(ClientError):
        wrong.get_object(Bucket=storage.bucket, Key=key)
    with pytest.raises(ClientError):
        wrong.delete_object(Bucket=storage.bucket, Key=key)
    assert _exists(storage, key)


def test_onekle_liste_yalnizca_o_onekin_dosyalarini_doner(storage: "Storage") -> None:
    # Hesap silinince "{workspace_id}/" önekiyle liste alınır. Sondaki / olmasa "ab/" de gelirdi.
    _put(storage, "a/1")
    _put(storage, "ab/1")

    listed = storage.client.list_objects_v2(Bucket=storage.bucket, Prefix=storage.key("a/"))
    assert [item["Key"] for item in listed.get("Contents", [])] == [storage.key("a/1")]


def test_liste_sayfa_sayfa_alinir(storage: "Storage") -> None:
    keys = sorted(_put(storage, f"sayfa/{index}") for index in range(3))

    seen: list[str] = []
    token: str | None = None
    for _ in range(10):
        if token is None:
            page = storage.client.list_objects_v2(
                Bucket=storage.bucket, Prefix=storage.key("sayfa/"), MaxKeys=1
            )
        else:
            page = storage.client.list_objects_v2(
                Bucket=storage.bucket,
                Prefix=storage.key("sayfa/"),
                MaxKeys=1,
                ContinuationToken=token,
            )
        # Bazı depolar MaxKeys'ten az dönebilir, fazlasını dönemez.
        assert len(page.get("Contents", [])) <= 1
        seen.extend(item["Key"] for item in page.get("Contents", []))
        if not page.get("IsTruncated"):
            break
        token = page["NextContinuationToken"]
    assert seen == keys


def test_kimlik_dosyayi_herkese_acamaz(storage: "Storage") -> None:
    # Bazı depolar ACL'yi hiç desteklemiyor ve isteği kabul edip yok sayabilir. Kanıt nesnenin
    # anonim olarak okunamaması.
    key = storage.key("acl-ile")
    try:
        storage.client.put_object(Bucket=storage.bucket, Key=key, Body=b"x", ACL="public-read")
    except ClientError:
        assert not _exists(storage, key)
    else:
        _assert_not_public(storage, key)

    other = _put(storage, "sonradan-acl")
    with contextlib.suppress(ClientError):
        storage.client.put_object_acl(Bucket=storage.bucket, Key=other, ACL="public-read")
    _assert_not_public(storage, other)


def test_kimlik_bucketin_kuralini_degistiremez(storage: "Storage") -> None:
    key = _put(storage, "gizli")
    policy = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": "*",
                "Action": "s3:GetObject",
                "Resource": f"arn:aws:s3:::{storage.bucket}/*",
            }
        ],
    }
    try:
        storage.client.put_bucket_policy(Bucket=storage.bucket, Policy=json.dumps(policy))
    except ClientError:
        pass
    else:
        storage.client.delete_bucket_policy(Bucket=storage.bucket)
        pytest.fail("Kimlik bucket'ın kuralını değiştirebildi")
    _assert_not_public(storage, key)


def test_kimlik_bucket_acamaz_ve_silemez(storage: "Storage") -> None:
    # Bucket'ta bu testin bir dosyası durur. Yetki yanlışlıkla verilmiş olsa bile silme boş
    # olmayan bucket'ta başarılı olamaz.
    _put(storage, "bucket-dolu")
    name = f"codit-test-{secrets.token_hex(6)}"
    client = storage.client
    try:
        client.create_bucket(Bucket=name)
    except ClientError:
        pass
    else:
        client.delete_bucket(Bucket=name)
        pytest.fail("Kimlik yeni bir bucket açabildi")

    with pytest.raises(ClientError):
        client.delete_bucket(Bucket=storage.bucket)
