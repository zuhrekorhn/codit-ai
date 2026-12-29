"""uploadFile: mesaja eklenecek görselin kontrolü ve kaydı (media-jobs.yaml, ADR 0021).

Sıra: dosyanın kontrolü, çalışma alanının sınırı, içerik denetimi, şifreleme, depo, satır. Satır
yazılamazsa depodaki nesne hemen silinir. O da silinemezse günlük kontrol bulur (orphan_check.py),
anahtarı hiçbir yerde kalmadığı için açılamaz.

Denetim (#368) sınırdan sonra, şifrelemeden önce duruyor. Sınırdan sonra olması, saatlik sınırı
aşan birinin sınırsız denetim çağrısı yaptırmasını engelliyor. Şifrelemeden önce olması,
engellenen görselin depoya hiç yazılmamasını sağlıyor.
"""

import logging
import uuid
from datetime import timedelta

from media_jobs_service.domain.image_file import object_key
from media_jobs_service.domain.uploaded_image import clean_image
from media_jobs_service.ports.file_cipher import FileCipher
from media_jobs_service.ports.file_store import FileStore
from media_jobs_service.ports.job_results import NewFile
from media_jobs_service.ports.moderation import Moderation
from media_jobs_service.ports.unavailable import UnavailableError
from media_jobs_service.ports.upload_settings import UploadSettingsReader
from media_jobs_service.ports.uploads import Uploads

logger = logging.getLogger(__name__)

# Depo çağrıları doluysa yer bu kadar beklenir, sonra 503.
STORE_WAIT_SECONDS = 5.0


class TooManyUploadsError(Exception):
    """Çalışma alanı son bir saatte sınır kadar görsel yükledi (429)."""


class WorkspaceDeletedError(Exception):
    """Hesap silindi, token'ı henüz geçerli (404)."""


class UploadFile:
    def __init__(
        self,
        uploads: Uploads,
        settings: UploadSettingsReader,
        store: FileStore,
        cipher: FileCipher,
        moderation: Moderation,
    ) -> None:
        self._uploads = uploads
        self._settings = settings
        self._store = store
        self._cipher = cipher
        self._moderation = moderation

    async def __call__(self, workspace_id: uuid.UUID, data: bytes) -> NewFile:
        """Kabul edilmeyen dosyada ImageRejectedError çıkar.

        İçerik denetiminden geçmeyen görselde ModerationBlockedError, denetim cevap vermezse
        ModerationUnavailableError çıkar (ports/moderation.py).
        """
        image = clean_image(data)
        state = await self._uploads.state(workspace_id, within=timedelta(hours=1))
        if state.is_deleted:
            raise WorkspaceDeletedError
        if state.recent >= (await self._settings.read()).images_per_hour:
            raise TooManyUploadsError
        # Denetime temizlenmiş görsel gidiyor: sağlayıcının göreceği pikseller bunlar, kullanıcının
        # yüklediği dosyada kalan EXIF ve ek baytlar denetime girmiyor.
        await self._moderation.check(image.content_type, image.content)
        file_id = uuid.uuid4()
        sealed = await self._cipher.seal(file_id, image.content)
        file = NewFile(
            id=file_id,
            object_key=object_key(workspace_id, file_id),
            content_type=image.content_type,
            size_bytes=len(image.content),
            width=image.width,
            height=image.height,
            key_encrypted=sealed.key_encrypted,
            master_key_id=sealed.master_key_id,
        )
        await self._store.put(file.object_key, sealed.content, wait=STORE_WAIT_SECONDS)
        try:
            await self._uploads.add(workspace_id, file)
        except UnavailableError:
            await self._delete(file)
            raise
        return file

    async def _delete(self, file: NewFile) -> None:
        try:
            await self._store.delete(file.object_key, wait=STORE_WAIT_SECONDS)
        except UnavailableError:
            logger.warning("files.delete_failed", extra={"file_id": str(file.id)})
