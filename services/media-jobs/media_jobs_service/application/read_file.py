"""getFileContent: dosyanın şifresi çözülmüş hali (media-jobs.yaml).

Sıra: satır, depodaki nesnenin boyutu, dosyanın anahtarı, içerik. Boyut tutmazsa gövde hiç
okunmaz. Kaydı olan ama okunamayan dosya kullanıcıya 404 döner, servis için hatadır.
"""

import logging
import uuid
from dataclasses import dataclass

from media_jobs_service.application.errors import MediaFileNotFoundError
from media_jobs_service.domain.image_file import EXTENSIONS, ContentType
from media_jobs_service.ports.file_cipher import FileCipher, FileUnreadableError, SealedFile
from media_jobs_service.ports.file_store import FileMissingError, FileSizeMismatchError, FileStore
from media_jobs_service.ports.stored_files import StoredFiles

logger = logging.getLogger(__name__)

# İndirmeler doluysa yer bu kadar beklenir, sonra 503 (adapters/storage_pool.py).
DOWNLOAD_WAIT_SECONDS = 2.0


@dataclass(frozen=True, repr=False)
class FileContent:
    content: bytes
    content_type: ContentType

    @property
    def extension(self) -> str:
        return EXTENSIONS[self.content_type]


class ReadFile:
    def __init__(self, files: StoredFiles, store: FileStore, cipher: FileCipher) -> None:
        self._files = files
        self._store = store
        self._cipher = cipher

    async def __call__(
        self, workspace_id: uuid.UUID, file_id: uuid.UUID, *, only_generated: bool = False
    ) -> FileContent:
        stored = await self._files.readable(workspace_id, file_id)
        if stored is None or (only_generated and stored.origin != "generated"):
            raise MediaFileNotFoundError
        try:
            content = await self._cipher.open(
                stored.id,
                SealedFile(
                    content=await self._store.get(
                        stored.object_key,
                        self._cipher.sealed_size(stored.size_bytes),
                        wait=DOWNLOAD_WAIT_SECONDS,
                    ),
                    key_encrypted=stored.key_encrypted,
                    master_key_id=stored.master_key_id,
                ),
            )
        except (FileMissingError, FileSizeMismatchError, FileUnreadableError) as error:
            # Nesne kaybolmuş, kesilmiş ya da değiştirilmiş. Kullanıcı bir şey yapamaz.
            logger.error(
                "files.unreadable", extra={"file_id": str(file_id), "reason": type(error).__name__}
            )
            raise MediaFileNotFoundError from None
        return FileContent(content, stored.content_type)
