"""Modele gidecek görsellerin baytlarını cevaptan hemen önce okur (ADR 0021)."""

import asyncio
import uuid
from collections.abc import Sequence

from chat_service.domain.completion import LoadedImage
from chat_service.domain.history import HistoryMessage
from chat_service.ports.attached_files import AttachedFiles

# Bu sürecin aynı anda indireceği görsel. Fazlası sırasını bekler.
MAX_DOWNLOADS = 4
# Kullanıcı cevabı bekliyor. Bu sürede okunamayan görselin yerine modele not gider.
LOAD_SECONDS = 10.0
# Bir istekte giden görsellerin toplamı.
MAX_TOTAL_BYTES = 20 * 1024 * 1024


class LoadImages:
    def __init__(self, files: AttachedFiles, *, seconds: float = LOAD_SECONDS) -> None:
        self._files = files
        self._seconds = seconds
        self._downloads = asyncio.Semaphore(MAX_DOWNLOADS)

    async def __call__(
        self, workspace_id: uuid.UUID, messages: Sequence[HistoryMessage]
    ) -> dict[uuid.UUID, LoadedImage]:
        """Okunabilen görseller. Toplam sınırı aşılırsa en yeniler kalır."""
        newest_first = [
            image.file_id for message in reversed(messages) for image in reversed(message.attached)
        ]
        tasks = [asyncio.create_task(self._read(workspace_id, file_id)) for file_id in newest_first]
        try:
            if tasks:
                await asyncio.wait(tasks, timeout=self._seconds)
        finally:
            for task in tasks:
                task.cancel()
        loaded: dict[uuid.UUID, LoadedImage] = {}
        room = MAX_TOTAL_BYTES
        for file_id, task in zip(newest_first, tasks, strict=True):
            image = task.result() if task.done() and not task.cancelled() else None
            if image is None:
                continue
            room -= len(image.content)
            if room < 0:
                break
            loaded[file_id] = image
        return loaded

    async def _read(self, workspace_id: uuid.UUID, file_id: uuid.UUID) -> LoadedImage | None:
        async with self._downloads:
            return await self._files.read(workspace_id, file_id)
