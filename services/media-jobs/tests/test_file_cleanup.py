"""İşaretli dosyaların silinmesi (application/file_cleanup.py), sahte satırlar ve sahte depoyla."""

import logging
import uuid
from datetime import timedelta

import pytest
from deleting_store import Store

from media_jobs_service.application.file_cleanup import BATCH, DeleteMarkedFiles
from media_jobs_service.ports.file_deletions import MarkedFile

pytestmark = pytest.mark.anyio


class Rows:
    """Silinmek üzere işaretlenmiş dosya satırları."""

    def __init__(self, count: int, *, late: int = 0, unattached: int = 0) -> None:
        self.marked = [MarkedFile(uuid.uuid4(), f"ws/{number}") for number in range(count)]
        self.late = [MarkedFile(uuid.uuid4(), f"ws/gec-{number}") for number in range(late)]
        self.unattached = [MarkedFile(uuid.uuid4(), f"ws/bos-{n}") for n in range(unattached)]
        self.kept_for: timedelta | None = None
        self.forgotten: list[uuid.UUID] = []

    async def mark_unattached(self, *, older_than: timedelta) -> int:
        self.kept_for = older_than
        count = len(self.unattached)
        self.marked += self.unattached
        self.unattached = []
        return count

    async def mark_late(self) -> int:
        count = len(self.late)
        self.marked += self.late
        self.late = []
        return count

    async def marked_files(self, *, limit: int) -> list[MarkedFile]:
        return self.marked[:limit]

    async def forget(self, file_id: uuid.UUID) -> None:
        self.forgotten.append(file_id)
        self.marked = [file for file in self.marked if file.id != file_id]


async def test_isaretli_dosyanin_once_nesnesi_sonra_satiri_silinir() -> None:
    rows, store = Rows(2), Store()
    keys = [file.object_key for file in rows.marked]
    ids = [file.id for file in rows.marked]

    assert await DeleteMarkedFiles(rows, store, call_seconds=1)() is True

    assert store.deleted == keys
    assert rows.forgotten == ids


async def test_tur_bir_partiyle_kalmaz_satir_bitene_kadar_doner() -> None:
    rows, store = Rows(BATCH * 2 + 3), Store()

    assert await DeleteMarkedFiles(rows, store, call_seconds=1)() is True

    assert len(store.deleted) == BATCH * 2 + 3
    assert rows.marked == []


async def test_nesnesi_silinemeyen_dosyanin_satiri_kalir(caplog: pytest.LogCaptureFixture) -> None:
    rows = Rows(3)
    stuck = rows.marked[1]
    store = Store(failing=frozenset({stuck.object_key}))

    assert await DeleteMarkedFiles(rows, store, call_seconds=1)() is False

    # Satır anahtarsız kalır, sonraki tur yeniden dener. Diğer dosyalar yine silinir.
    assert rows.marked == [stuck]
    assert len(rows.forgotten) == 2
    [warning] = [r for r in caplog.records if r.message == "files.delete_failed"]
    assert warning.levelno == logging.WARNING
    assert warning.file_id == str(stuck.id)  # type: ignore[attr-defined]


async def test_depo_cagrisina_sure_kalmadiysa_silme_baslamaz() -> None:
    rows, store = Rows(2), Store()

    # Depo çağrısının en kötü süresi turun kendisinden uzun.
    cleanup = DeleteMarkedFiles(rows, store, call_seconds=10, turn_seconds=1)

    assert await cleanup() is False
    assert store.deleted == []
    assert len(rows.marked) == 2


async def test_isaretli_dosya_yoksa_depoya_gidilmez() -> None:
    store = Store()

    assert await DeleteMarkedFiles(Rows(0), store, call_seconds=1)() is True
    assert store.deleted == []


async def test_silmeden_sonra_gelen_dosyalar_ayni_turda_silinir() -> None:
    rows, store = Rows(1, late=2), Store()

    assert await DeleteMarkedFiles(rows, store, call_seconds=1)() is True

    assert sorted(store.deleted) == ["ws/0", "ws/gec-0", "ws/gec-1"]
    assert rows.marked == []


async def test_mesaja_baglanmayan_yukleme_bir_gun_sonra_silinir() -> None:
    rows, store = Rows(0, unattached=1), Store()

    assert await DeleteMarkedFiles(rows, store, call_seconds=1)() is True

    assert rows.kept_for == timedelta(hours=24)
    assert store.deleted == ["ws/bos-0"]
