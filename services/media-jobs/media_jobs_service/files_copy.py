"""Depodaki bütün dosyaları tek bir tar akışına yazar ya da o akıştan geri yükler.

scripts/db_backup.py bu komutu servisin kendi imajıyla çalıştırır. Deponun adresi ve anahtarı
serviste zaten var, bu yüzden hangi S3 uyumlu depo seçilirse seçilsin aynı komut çalışır:

    python -m media_jobs_service.files_copy save > files.tar
    python -m media_jobs_service.files_copy load < files.tar

Dosyalar şifreli kopyalanır. Anahtarları media_jobs veritabanında, onları açan ana anahtar
ise ikisinde de yok (ADR 0016).
"""

import io
import sys
import tarfile
from typing import IO, TYPE_CHECKING

from botocore.exceptions import ClientError

from media_jobs_service.adapters.s3_file_store import storage_client
from media_jobs_service.config import StorageSettings

if TYPE_CHECKING:
    from types_boto3_s3 import S3Client

PAGE = 1000


def save_files(
    client: "S3Client", bucket: str, out: IO[bytes], *, prefix: str = "", page: int = PAGE
) -> int:
    """Kopyalanan dosya sayısını döner."""
    count = 0
    after = ""
    # "w|": akış geri sarılmadan yazılır, dosyalar tek tek bellekten geçer.
    with tarfile.open(fileobj=out, mode="w|") as archive:
        while True:
            response = client.list_objects_v2(
                Bucket=bucket, Prefix=prefix, StartAfter=after, MaxKeys=page
            )
            keys = [item["Key"] for item in response.get("Contents", [])]
            for key in keys:
                data = _read(client, bucket, key)
                if data is None:
                    continue
                entry = tarfile.TarInfo(key)
                entry.size = len(data)
                archive.addfile(entry, io.BytesIO(data))
                count += 1
            if not response.get("IsTruncated") or not keys:
                return count
            after = keys[-1]


def _read(client: "S3Client", bucket: str, key: str) -> bytes | None:
    try:
        return client.get_object(Bucket=bucket, Key=key)["Body"].read()
    except ClientError as error:
        # Listelendikten sonra silinmiş. Kaydı da silindiği için yedekte olması gerekmez.
        if error.response.get("Error", {}).get("Code") == "NoSuchKey":
            return None
        raise


def load_files(client: "S3Client", bucket: str, source: IO[bytes]) -> int:
    """Yüklenen dosya sayısını döner. Dosyalar hiç değişmediği için tekrar yüklemek zararsızdır."""
    count = 0
    with tarfile.open(fileobj=source, mode="r|") as archive:
        for entry in archive:
            body = archive.extractfile(entry)
            if body is None:
                continue
            client.put_object(
                Bucket=bucket,
                Key=entry.name,
                Body=body.read(),
                ContentType="application/octet-stream",
            )
            count += 1
    return count


def main() -> None:
    if sys.argv[1:] not in (["save"], ["load"]):
        raise SystemExit("Kullanım: python -m media_jobs_service.files_copy save|load")
    # Alanlar ortam değişkenlerinden dolar.
    settings = StorageSettings()
    client = storage_client(
        endpoint=settings.storage_endpoint,
        region=settings.storage_region,
        addressing_style=settings.storage_addressing_style,
        access_key=settings.storage_access_key.get_secret_value(),
        secret_key=settings.storage_secret_key.get_secret_value(),
    )
    if sys.argv[1] == "save":
        count = save_files(client, settings.storage_bucket, sys.stdout.buffer)
    else:
        count = load_files(client, settings.storage_bucket, sys.stdin.buffer)
    # stdout'tan yedeğin kendisi akıyor.
    sys.stderr.write(f"{count} dosya\n")


if __name__ == "__main__":
    main()
