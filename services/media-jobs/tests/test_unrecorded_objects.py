"""Silinen hesabın depoda kaydı olmayan nesneleri (application/file_cleanup.py), sahte satırlar,
sahte liste ve sahte depoyla."""

import uuid
from datetime import UTC, datetime

import pytest
from deleting_store import Store

from media_jobs_service.application.file_cleanup import (
    CLOSED_PREFIX_LISTED_FOR,
    DeleteUnrecordedObjects,
)
from media_jobs_service.ports.file_store import FileStoreBusyError
from media_jobs_service.ports.stored_objects import StoredObject

pytestmark = pytest.mark.anyio

CLOSED, OPEN = uuid.uuid4(), uuid.uuid4()
NOW = datetime(2026, 12, 21, 12, tzinfo=UTC)


class Rows:
    def __init__(self, *, closed: list[uuid.UUID], recorded: set[str]) -> None:
        self.closed = closed
        self.recorded = recorded
        self.asked_within: object = None

    async def closed_workspaces(self, *, within: object) -> list[uuid.UUID]:
        self.asked_within = within
        return self.closed

    async def recorded_keys(self, keys: list[str]) -> set[str]:
        return self.recorded & set(keys)


class Listing:
    def __init__(self, keys: list[str], *, failing: bool = False) -> None:
        self.keys = sorted(keys)
        self.failing = failing
        self.pages = 0

    async def list_page(
        self, prefix: str, *, after: str | None, limit: int, wait: float
    ) -> list[StoredObject]:
        if self.failing:
            raise FileStoreBusyError()
        self.pages += 1
        chosen = [k for k in self.keys if k.startswith(prefix) and (after is None or k > after)]
        return [StoredObject(key, NOW) for key in chosen[:limit]]


def _key(workspace_id: uuid.UUID) -> str:
    return f"{workspace_id}/{uuid.uuid4()}"


async def test_silinen_alanin_kaydi_olmayan_nesnesi_silinir() -> None:
    orphan, recorded, other = _key(CLOSED), _key(CLOSED), _key(OPEN)
    rows = Rows(closed=[CLOSED], recorded={recorded})
    store = Store()

    run = DeleteUnrecordedObjects(rows, Listing([orphan, recorded, other]), store, call_seconds=1)

    assert await run() is True
    # Kaydı olan nesneyi işaretli satırıyla silme döngüsü siler. Açık alana hiç bakılmaz.
    assert store.deleted == [orphan]
    assert rows.asked_within == CLOSED_PREFIX_LISTED_FOR


async def test_kimlik_biciminde_olmayan_nesneye_dokunulmaz() -> None:
    keys = [f"{CLOSED}/notlar.txt", f"{CLOSED}/{uuid.uuid4()}/ek"]
    store = Store()

    run = DeleteUnrecordedObjects(
        Rows(closed=[CLOSED], recorded=set()), Listing(keys), store, call_seconds=1
    )

    assert await run() is True
    assert store.deleted == []


async def test_birden_cok_sayfa_sonuna_kadar_okunur() -> None:
    keys = [_key(CLOSED) for _ in range(5)]
    listing, store = Listing(keys), Store()

    run = DeleteUnrecordedObjects(
        Rows(closed=[CLOSED], recorded=set()), listing, store, call_seconds=1, page_size=2
    )

    assert await run() is True
    assert sorted(store.deleted) == sorted(keys)
    assert listing.pages == 3


async def test_silinen_alan_yoksa_depoya_gidilmez() -> None:
    listing = Listing([_key(OPEN)])

    run = DeleteUnrecordedObjects(Rows(closed=[], recorded=set()), listing, Store(), call_seconds=1)

    assert await run() is True
    assert listing.pages == 0


async def test_depoya_ulasilamazsa_tur_basarisiz_biter() -> None:
    run = DeleteUnrecordedObjects(
        Rows(closed=[CLOSED], recorded=set()),
        Listing([_key(CLOSED)], failing=True),
        Store(),
        call_seconds=1,
    )

    assert await run() is False


async def test_silinemeyen_nesne_turu_basarisiz_yapar_digerleri_silinir() -> None:
    failing, deleted = _key(CLOSED), _key(CLOSED)
    store = Store(failing=frozenset({failing}))

    run = DeleteUnrecordedObjects(
        Rows(closed=[CLOSED], recorded=set()), Listing([failing, deleted]), store, call_seconds=1
    )

    assert await run() is False
    assert store.deleted == [deleted]


async def test_sure_kalmadiysa_depoya_gidilmez() -> None:
    listing = Listing([_key(CLOSED)])

    run = DeleteUnrecordedObjects(
        Rows(closed=[CLOSED], recorded=set()), listing, Store(), call_seconds=5, turn_seconds=1
    )

    assert await run() is False
    assert listing.pages == 0
