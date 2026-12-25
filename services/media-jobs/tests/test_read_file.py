"""ReadFile: satır, depo ve şifre sırası. Sahte parçalarla. Gerçek uç test_files_api.py'de."""

import logging
import uuid

import pytest

from media_jobs_service.application.errors import MediaFileNotFoundError
from media_jobs_service.application.read_file import DOWNLOAD_WAIT_SECONDS, ReadFile
from media_jobs_service.ports.file_cipher import FileUnreadableError, SealedFile
from media_jobs_service.ports.file_store import FileMissingError, FileSizeMismatchError
from media_jobs_service.ports.stored_files import StoredFile
from media_jobs_service.ports.unavailable import UnavailableError

pytestmark = pytest.mark.anyio

WORKSPACE = uuid.uuid4()
FILE = StoredFile(
    id=uuid.uuid4(),
    workspace_id=WORKSPACE,
    origin="uploaded",
    object_key=f"{WORKSPACE}/dosya",
    content_type="image/webp",
    size_bytes=100,
    key_encrypted=b"anahtar",
    master_key_id="mk1",
)


class _Files:
    def __init__(self, found: StoredFile | None) -> None:
        self.found = found
        self.asked: list[tuple[uuid.UUID, uuid.UUID]] = []

    async def readable(self, workspace_id: uuid.UUID, file_id: uuid.UUID) -> StoredFile | None:
        self.asked.append((workspace_id, file_id))
        return self.found


class _Store:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.gets: list[tuple[str, int, float]] = []

    async def put(self, key: str, data: bytes, *, wait: float) -> None:
        raise AssertionError("okurken yazılmaz")

    async def get(self, key: str, expected_size: int, *, wait: float) -> bytes:
        self.gets.append((key, expected_size, wait))
        if self.error is not None:
            raise self.error
        return b"sifreli"

    async def delete(self, key: str, *, wait: float) -> None:
        raise AssertionError("okurken silinmez")


class _Cipher:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.opened: list[tuple[uuid.UUID, SealedFile]] = []

    def sealed_size(self, size: int) -> int:
        return size + 28

    async def seal(self, file_id: uuid.UUID, content: bytes) -> SealedFile:
        raise AssertionError("okurken şifrelenmez")

    async def open(self, file_id: uuid.UUID, sealed: SealedFile) -> bytes:
        self.opened.append((file_id, sealed))
        if self.error is not None:
            raise self.error
        return b"gorsel"


async def test_dosya_depodan_beklenen_boyutla_okunup_kendi_anahtariyla_acilir() -> None:
    files, store, cipher = _Files(FILE), _Store(), _Cipher()

    found = await ReadFile(files, store, cipher)(WORKSPACE, FILE.id)

    assert (found.content, found.content_type, found.extension) == (b"gorsel", "image/webp", "webp")
    assert files.asked == [(WORKSPACE, FILE.id)]
    assert store.gets == [(FILE.object_key, 128, DOWNLOAD_WAIT_SECONDS)]
    [(file_id, sealed)] = cipher.opened
    assert file_id == FILE.id
    assert (sealed.content, sealed.key_encrypted, sealed.master_key_id) == (
        b"sifreli",
        b"anahtar",
        "mk1",
    )


async def test_satiri_olmayan_dosya_depoya_sorulmadan_bulunmaz() -> None:
    store = _Store()

    with pytest.raises(MediaFileNotFoundError):
        await ReadFile(_Files(None), store, _Cipher())(WORKSPACE, FILE.id)

    assert store.gets == []


@pytest.mark.parametrize(
    ("store_error", "cipher_error", "reason"),
    [
        (FileMissingError(), None, "FileMissingError"),
        (FileSizeMismatchError(), None, "FileSizeMismatchError"),
        (None, FileUnreadableError(), "FileUnreadableError"),
    ],
)
async def test_okunamayan_dosya_bulunmaz_ve_hata_olarak_yazilir(
    store_error: Exception | None,
    cipher_error: Exception | None,
    reason: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    read = ReadFile(_Files(FILE), _Store(store_error), _Cipher(cipher_error))

    with pytest.raises(MediaFileNotFoundError):
        await read(WORKSPACE, FILE.id)

    [record] = [r for r in caplog.records if r.message == "files.unreadable"]
    assert record.levelno == logging.ERROR
    assert (record.file_id, record.reason) == (str(FILE.id), reason)  # type: ignore[attr-defined]


@pytest.mark.parametrize("part", ["store", "cipher"])
async def test_depo_ya_da_ana_anahtar_yoksa_hata_oldugu_gibi_gecer(part: str) -> None:
    error = UnavailableError("storage" if part == "store" else "master-key")
    store = _Store(error if part == "store" else None)
    cipher = _Cipher(error if part == "cipher" else None)

    with pytest.raises(UnavailableError) as raised:
        await ReadFile(_Files(FILE), store, cipher)(WORKSPACE, FILE.id)

    assert raised.value is error
