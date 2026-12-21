"""Depoda kaydı olmayan nesnelerin günlük kontrolü (application/orphan_check.py), sahte satırlar,
sahte liste ve sahte depoyla (ADR 0016, "Sahipsiz nesne")."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from deleting_store import Store

from media_jobs_service.application.orphan_check import MAX_DELETES, FindOrphanObjects
from media_jobs_service.ports.file_store import FileStoreBusyError
from media_jobs_service.ports.stored_objects import StoredObject

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 21, 12, tzinfo=UTC)
OLD = NOW - timedelta(hours=25)
FRESH = NOW - timedelta(hours=23)


class Rows:
    def __init__(self, recorded: set[str], *, has_files: bool | None = None) -> None:
        self.recorded = recorded
        self.files = bool(recorded) if has_files is None else has_files

    async def has_files(self) -> bool:
        return self.files

    async def recorded_keys(self, keys: list[str]) -> set[str]:
        return self.recorded & set(keys)


class Listing:
    def __init__(self, objects: list[StoredObject], *, failing: bool = False) -> None:
        self.objects = sorted(objects, key=lambda stored: stored.key)
        self.failing = failing

    async def list_page(
        self, prefix: str, *, after: str | None, limit: int, wait: float
    ) -> list[StoredObject]:
        if self.failing:
            raise FileStoreBusyError()
        chosen = [
            o for o in self.objects if o.key.startswith(prefix) and (after is None or o.key > after)
        ]
        return chosen[:limit]


def _key() -> str:
    return f"{uuid.uuid4()}/{uuid.uuid4()}"


def _check(
    rows: Rows, objects: list[StoredObject], store: Store, *, delete: bool = True, **options: int
) -> FindOrphanObjects:
    return FindOrphanObjects(
        rows, Listing(objects), store, delete=delete, now=lambda: NOW, call_seconds=1, **options
    )


def _recorded(count: int) -> list[StoredObject]:
    return [StoredObject(_key(), OLD) for _ in range(count)]


async def test_yirmi_dort_saatten_eski_kaydi_olmayan_nesne_silinir() -> None:
    kept = _recorded(3)
    orphan, fresh = StoredObject(_key(), OLD), StoredObject(_key(), FRESH)
    store = Store()

    check = _check(Rows({o.key for o in kept}), [*kept, orphan, fresh], store)

    assert await check() is True
    # Yeni nesnenin satırı henüz yazılıyor olabilir.
    assert store.deleted == [orphan.key]


async def test_kimlik_biciminde_olmayan_nesneye_dokunulmaz() -> None:
    kept = _recorded(3)
    others = [StoredObject("yedek/eski.tar", OLD), StoredObject(f"{uuid.uuid4()}/x", OLD)]
    store = Store()

    assert await _check(Rows({o.key for o in kept}), [*kept, *others], store)() is True

    assert store.deleted == []


async def test_ayar_kapaliyken_yalnizca_sayilir(caplog: pytest.LogCaptureFixture) -> None:
    kept = _recorded(3)
    orphan = StoredObject(_key(), OLD)
    store = Store()
    caplog.set_level(logging.INFO)

    check = _check(Rows({o.key for o in kept}), [*kept, orphan], store, delete=False)

    assert await check() is True
    assert store.deleted == []
    found = [r for r in caplog.records if r.message == "files.orphans_found"]
    assert [(r.__dict__["orphans"], r.__dict__["candidates"]) for r in found] == [(1, 4)]


async def test_veritabaninda_dosya_yokken_depo_doluysa_durur_ve_hata_yazar(
    caplog: pytest.LogCaptureFixture,
) -> None:
    store = Store()

    assert await _check(Rows(set()), _recorded(2), store)() is True

    assert store.deleted == []
    stopped = [r for r in caplog.records if r.message == "files.orphan_check_stopped"]
    assert [(r.levelname, r.__dict__["reason"]) for r in stopped] == [("ERROR", "empty_database")]


async def test_adaylarin_yarisindan_fazlasi_sahipsizse_durur(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Yanlış ya da yedekten dönmüş bir veritabanı böyle görünür.
    kept = _recorded(9)
    store = Store()

    check = _check(Rows({o.key for o in kept}), [*kept, *_recorded(11)], store)

    assert await check() is True
    assert store.deleted == []
    stopped = [r for r in caplog.records if r.message == "files.orphan_check_stopped"]
    assert [r.__dict__["reason"] for r in stopped] == ["too_many_orphans"]


async def test_az_adayda_oran_freni_calismaz() -> None:
    kept = _recorded(1)
    orphans = _recorded(2)
    store = Store()

    assert await _check(Rows({o.key for o in kept}), [*kept, *orphans], store)() is True

    assert sorted(store.deleted) == sorted(o.key for o in orphans)


async def test_bir_turda_en_fazla_ust_sinir_kadar_silinir() -> None:
    kept = _recorded(4)
    orphans = _recorded(3)
    store = Store()

    check = _check(Rows({o.key for o in kept}), [*kept, *orphans], store, max_deletes=2)

    assert await check() is True
    assert len(store.deleted) == 2
    assert MAX_DELETES == 1000


async def test_sayfalar_sonuna_kadar_okunur() -> None:
    kept = _recorded(4)
    orphans = _recorded(3)
    store = Store()

    check = _check(Rows({o.key for o in kept}), [*kept, *orphans], store, page_size=2)

    assert await check() is True
    assert sorted(store.deleted) == sorted(o.key for o in orphans)


async def test_depoya_ulasilamazsa_tur_basarisiz_biter() -> None:
    check = FindOrphanObjects(
        Rows({"a"}),
        Listing([], failing=True),
        Store(),
        delete=True,
        now=lambda: NOW,
        call_seconds=1,
    )

    assert await check() is False


async def test_liste_turda_bitmezse_silme_baslamaz() -> None:
    kept = _recorded(3)
    store = Store()

    check = _check(
        Rows({o.key for o in kept}), [*kept, *_recorded(1)], store, page_size=1, turn_seconds=0
    )

    assert await check() is False
    assert store.deleted == []
