"""S3 uyumlu depo (yerelde SeaweedFS). ports/file_store.py'nin gerçek hali, ADR 0016.

Kod S3'ün yalnızca PutObject, GetObject, DeleteObject ve ListObjectsV2 isteklerini kullanır.
Bütünlüğü şifrenin doğrulama etiketi sağlar, bu yüzden botocore'un CRC32 eki kapalı.
"""

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Literal

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from media_jobs_service.adapters.storage_pool import WORKERS, StoragePool
from media_jobs_service.ports.file_store import FileMissingError, FileSizeMismatchError
from media_jobs_service.ports.stored_objects import StoredObject
from media_jobs_service.ports.unavailable import UnavailableError

if TYPE_CHECKING:
    from types_boto3_s3 import S3Client

logger = logging.getLogger(__name__)

CONNECT_SECONDS = 2
READ_SECONDS = 10
ATTEMPTS = 3
# Bir depo çağrısının en kötü süresi: üç deneme, her biri bağlantı ve okuma süresi, artı
# denemeler arasındaki bekleme. İşin süre bütçesi bununla hesaplanır.
STORAGE_WORST_SECONDS = ATTEMPTS * (CONNECT_SECONDS + READ_SECONDS) + 3

_MISSING = {"NoSuchKey", "404"}


def storage_client(
    *,
    endpoint: str,
    region: str,
    addressing_style: Literal["path", "virtual"],
    access_key: str,
    secret_key: str,
) -> "S3Client":
    """İstemci süreç başına bir kez kurulur. boto3'ün varsayılan session'ı thread'ler arasında
    güvenli değil, bu yüzden kendi session'ı var."""
    config = Config(
        region_name=region,
        signature_version="s3v4",
        s3={"addressing_style": addressing_style},
        max_pool_connections=WORKERS,
        connect_timeout=CONNECT_SECONDS,
        read_timeout=READ_SECONDS,
        retries={"mode": "standard", "max_attempts": ATTEMPTS},
        request_checksum_calculation="when_required",
        response_checksum_validation="when_required",
    )
    return boto3.session.Session().client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        config=config,
    )


class S3FileStore:
    def __init__(self, client: "S3Client", bucket: str, pool: StoragePool) -> None:
        self._client = client
        self._bucket = bucket
        self._pool = pool

    async def put(self, key: str, data: bytes, *, wait: float) -> None:
        def call() -> None:
            self._client.put_object(
                Bucket=self._bucket, Key=key, Body=data, ContentType="application/octet-stream"
            )

        await self._run("put", call, wait=wait)

    async def get(self, key: str, expected_size: int, *, wait: float) -> bytes:
        def call() -> bytes:
            response = self._client.get_object(Bucket=self._bucket, Key=key)
            body = response["Body"]
            try:
                # Boyut tutmuyorsa gövde hiç okunmaz.
                if response["ContentLength"] != expected_size:
                    raise FileSizeMismatchError
                data = body.read()
            finally:
                body.close()
            if len(data) != expected_size:
                raise FileSizeMismatchError
            return data

        return await self._run("get", call, wait=wait, download=True)

    async def delete(self, key: str, *, wait: float) -> None:
        def call() -> None:
            try:
                self._client.delete_object(Bucket=self._bucket, Key=key)
            except ClientError as error:
                # S3 olmayan nesneyi silince 204 döner. Bazı uyumlu depolar 404 dönüyor.
                if _code(error) not in _MISSING:
                    raise

        await self._run("delete", call, wait=wait)

    async def list_page(
        self, prefix: str, *, after: str | None, limit: int, wait: float
    ) -> list[StoredObject]:
        def call() -> list[StoredObject]:
            # StartAfter ile sayfa, sürekli bir devam belirteci tutmadan alınır.
            response = self._client.list_objects_v2(
                Bucket=self._bucket, Prefix=prefix, StartAfter=after or "", MaxKeys=limit
            )
            return [
                StoredObject(item["Key"], item["LastModified"])
                for item in response.get("Contents", [])
            ]

        return await self._run("list", call, wait=wait)

    async def _run[T](
        self, operation: str, call: Callable[[], T], *, wait: float, download: bool = False
    ) -> T:
        try:
            return await self._pool.run(call, wait=wait, download=download)
        except ClientError as error:
            code = _code(error)
            if operation == "get" and code in _MISSING:
                raise FileMissingError from None
            # Yetki, imza ya da bucket hatası ayarla düzelir, kendiliğinden geçmez.
            logger.error(
                "storage.refused",
                extra={"operation": operation, "code": code, "status": _status(error)},
            )
            raise UnavailableError("storage") from None
        except BotoCoreError as error:
            # Bağlantı, zaman aşımı ya da yarıda kesilen gövde. Denemeler tükendi.
            logger.warning(
                "storage.unavailable", extra={"operation": operation, "error": type(error).__name__}
            )
            raise UnavailableError("storage") from None


def _code(error: ClientError) -> str:
    return str(error.response.get("Error", {}).get("Code", ""))


def _status(error: ClientError) -> int | None:
    return error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
