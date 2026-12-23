"""Modele gidecek görsellerin okunması: süre, toplam boyut ve okunamayan görsel."""

import asyncio
import uuid

import pytest

from chat_service.application import load_images
from chat_service.application.load_images import LoadImages
from chat_service.domain.completion import LoadedImage
from chat_service.domain.history import AttachedImage, HistoryMessage

pytestmark = pytest.mark.anyio
WORKSPACE = uuid.uuid4()
OLD, NEW = (AttachedImage(uuid.uuid4(), 640, 480) for _ in range(2))
MESSAGES = [HistoryMessage("user", (), (OLD,)), HistoryMessage("user", (), (NEW,))]


class FakeFiles:
    def __init__(self, sizes: dict[uuid.UUID, int], hanging: uuid.UUID | None = None) -> None:
        self._sizes = sizes
        self._hanging = hanging
        self.running = self.most_running = 0

    async def read(self, workspace_id: uuid.UUID, file_id: uuid.UUID) -> LoadedImage | None:
        assert workspace_id == WORKSPACE
        self.running += 1
        self.most_running = max(self.most_running, self.running)
        try:
            await asyncio.sleep(60 if file_id == self._hanging else 0)
        finally:
            self.running -= 1
        size = self._sizes.get(file_id)
        return None if size is None else LoadedImage("image/png", b"a" * size)


async def test_okunamayan_gorsel_digerlerini_engellemez() -> None:
    loaded = await LoadImages(FakeFiles({NEW.file_id: 3}))(WORKSPACE, MESSAGES)

    assert loaded == {NEW.file_id: LoadedImage("image/png", b"aaa")}


async def test_susan_dosya_sure_dolunca_birakilir() -> None:
    files = FakeFiles({OLD.file_id: 1, NEW.file_id: 1}, hanging=NEW.file_id)

    async with asyncio.timeout(5):
        loaded = await LoadImages(files, seconds=0.05)(WORKSPACE, MESSAGES)
    await asyncio.sleep(0)

    assert (list(loaded), files.running) == ([OLD.file_id], 0)


async def test_toplam_sinir_asilinca_en_yeniler_kalir(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(load_images, "MAX_TOTAL_BYTES", 5)
    files = FakeFiles({OLD.file_id: 3, NEW.file_id: 3})

    assert list(await LoadImages(files)(WORKSPACE, MESSAGES)) == [NEW.file_id]


async def test_ayni_anda_en_fazla_dort_gorsel_iner() -> None:
    images = tuple(AttachedImage(uuid.uuid4(), 1, 1) for _ in range(10))
    files = FakeFiles({image.file_id: 1 for image in images})

    loaded = await LoadImages(files)(WORKSPACE, [HistoryMessage("user", (), images)])

    assert (len(loaded), files.most_running) == (10, 4)
