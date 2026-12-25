"""getFileContent, width ve height ile: üretilen görselin istenen boyuttaki hali (ADR 0022).

Boyutlandırılmış dosya saklanmaz, her istekte özgün görselden yapılır. Böylece silinecek ikinci bir
dosya olmaz.
"""

import logging
import uuid
from dataclasses import replace

from media_jobs_service.application.read_file import FileContent, ReadFile
from media_jobs_service.ports.image_resizer import ImageNotResizableError, ImageResizer

logger = logging.getLogger(__name__)

# Süren boyutlandırmalar doluysa yer bu kadar beklenir, sonra 503. En büyük boyut ~2 sn sürüyor.
RESIZE_WAIT_SECONDS = 5.0


class ResizeFile:
    def __init__(self, read_file: ReadFile, resizer: ImageResizer) -> None:
        self._read_file = read_file
        self._resizer = resizer

    async def __call__(
        self, workspace_id: uuid.UUID, file_id: uuid.UUID, size: tuple[int, int]
    ) -> FileContent:
        found = await self._read_file(workspace_id, file_id, only_generated=True)
        try:
            content = await self._resizer.resize(
                found.content, found.content_type, size, wait=RESIZE_WAIT_SECONDS
            )
        except ImageNotResizableError:
            logger.error("files.not_resizable", extra={"file_id": str(file_id)})
            raise
        return replace(found, content=content)
