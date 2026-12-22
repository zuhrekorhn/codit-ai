"""Fiyatları listeyle karşılaştıran iş, sahte kaynaklar ve sahte kayıtla."""

import asyncio
import dataclasses
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest

from model_service.application.update_prices import UpdatePrices
from model_service.domain.known_model import (
    KnownKind,
    KnownModel,
    KnownModels,
    PriceSourceUnreachableError,
)
from model_service.domain.managed_model import SYSTEM_USER_ID, Price, PriceAmounts
from model_service.domain.price_change import OpenStatus, WatchedPrice

NOW = datetime(2026, 12, 23, 12, tzinfo=UTC)
OLD = PriceAmounts(100, 200, None, None, None, None)
USUAL = PriceAmounts(150, 300, None, None, None, None)
HIGH = PriceAmounts(900, 1800, None, None, None, None)


def _watched(name: str = "gpt-6-luna", open_since: datetime | None = None) -> WatchedPrice:
    model_id = uuid.uuid4()
    price = Price(uuid.uuid4(), model_id, OLD, NOW - timedelta(days=9), SYSTEM_USER_ID, NOW)
    return WatchedPrice(
        model_id=model_id,
        provider="openai",
        gateway_model_name=f"openai/{name}",
        kind="text",
        current=price,
        upcoming=None,
        was_same=True,
        confirmed=OLD,
        rejected=None,
        open_since=open_since,
    )


def _known(price: PriceAmounts | None, name: str = "gpt-6-luna") -> KnownModel:
    return KnownModel(
        provider="openai",
        gateway_model_name=name,
        kind="text",
        is_available=True,
        is_supported=True,
        capabilities=(),
        reasoning_efforts=(),
        max_input_tokens=None,
        max_output_tokens=None,
        price=price,
        is_price_complete=True,
        price_changes_at=None,
        has_off_peak_price=False,
        closes_at=None,
        successor=None,
    )


class _Source:
    def __init__(self, *models: KnownModel, is_remote: bool = True, failures: int = 0) -> None:
        self._known = KnownModels(models, NOW, is_remote)
        self._failures = failures
        self.reads = 0

    async def read(self) -> KnownModels:
        self.reads += 1
        if self.reads <= self._failures:
            raise RuntimeError
        return self._known


class _Second:
    def __init__(self, answer: PriceAmounts | Exception | None = None) -> None:
        self._answer = answer
        self.asked: list[str] = []

    async def __call__(self, gateway_model_name: str, kind: KnownKind) -> PriceAmounts | None:
        self.asked.append(gateway_model_name)
        if isinstance(self._answer, Exception):
            raise self._answer
        return self._answer


class _Changes:
    """Yazılanları sırayla tutar."""

    def __init__(self, *watched: WatchedPrice, broken: uuid.UUID | None = None) -> None:
        self._watched = watched
        self._broken = broken
        self.written: list[tuple[object, ...]] = []
        self.marked = asyncio.Event()
        self.checks: list[Sequence[uuid.UUID]] = []

    async def watched(self) -> Sequence[WatchedPrice]:
        return self._watched

    async def mark_checked(self, unlisted: Sequence[uuid.UUID]) -> None:
        self.checks.append(unlisted)

    async def mark_same(self, watched: WatchedPrice) -> bool:
        if watched.model_id == self._broken:
            raise RuntimeError
        self.written.append(("same",))
        self.marked.set()
        return True

    async def apply(
        self,
        watched: WatchedPrice,
        listed: PriceAmounts,
        second: PriceAmounts | None,
        *,
        is_confirmed: bool,
    ) -> bool:
        self.written.append(("applied", listed, second, is_confirmed))
        return True

    async def hold(
        self,
        watched: WatchedPrice,
        listed: PriceAmounts,
        second: PriceAmounts | None,
        status: OpenStatus,
    ) -> bool:
        self.written.append((status, listed, second))
        return True


async def _run(
    source: _Source, second: _Second, changes: _Changes, *, can_write: bool = True
) -> None:
    await UpdatePrices(source, second, changes, can_write=can_write, clock=lambda: NOW).run_once()


def test_ayni_fiyat_isaretlenir_ve_ikinci_kaynaga_gidilmez() -> None:
    second, changes = _Second(), _Changes(_watched())
    asyncio.run(_run(_Source(_known(OLD)), second, changes))
    assert (changes.written, second.asked) == ([("same",)], [])
    assert changes.checks == [[]]


def test_olagan_degisiklik_hemen_kaydedilir() -> None:
    second, changes = _Second(), _Changes(_watched())
    asyncio.run(_run(_Source(_known(USUAL)), second, changes))
    assert (changes.written, second.asked) == ([("applied", USUAL, None, False)], [])


@pytest.mark.parametrize(
    ("answer", "hours", "expected"),
    [
        (HIGH, 0, ("applied", HIGH, HIGH, True)),
        (OLD, 0, ("waiting", HIGH, OLD)),
        (None, 23, ("waiting", HIGH, None)),
        (OLD, 24, ("asking", HIGH, OLD)),
        (PriceSourceUnreachableError(), 1, ("waiting", HIGH, None)),
        (PriceSourceUnreachableError(), 24, ("asking", HIGH, None)),
    ],
)
def test_olagan_disi_degisiklik_ikinci_kaynaga_sorulur(
    answer: PriceAmounts | Exception | None, hours: int, expected: tuple[object, ...]
) -> None:
    second = _Second(answer)
    changes = _Changes(_watched(open_since=NOW - timedelta(hours=hours)))
    asyncio.run(_run(_Source(_known(HIGH)), second, changes))
    assert (changes.written, second.asked) == ([expected], ["gpt-6-luna"])


@pytest.mark.parametrize("listed", [USUAL, HIGH])
def test_yazma_kapaliyken_her_degisiklik_yoneticiye_sorulur(listed: PriceAmounts) -> None:
    changes = _Changes(_watched())
    asyncio.run(_run(_Source(_known(listed)), _Second(HIGH), changes, can_write=False))
    assert [row[0] for row in changes.written] == ["asking"]


def test_eski_listeyle_karsilastirma_yapilmaz() -> None:
    changes = _Changes(_watched())
    asyncio.run(_run(_Source(_known(USUAL), is_remote=False), _Second(), changes))
    assert (changes.written, changes.checks) == ([], [])


@pytest.mark.parametrize(
    "known",
    [
        _known(None),
        _known(USUAL, name="baska-model"),
        dataclasses.replace(_known(USUAL), is_price_complete=False),
        dataclasses.replace(_known(USUAL), kind="image"),
    ],
)
def test_fiyati_okunamayan_modele_dokunulmaz_ve_adi_bildirilir(known: KnownModel) -> None:
    watched = _watched()
    changes = _Changes(watched)
    asyncio.run(_run(_Source(known), _Second(), changes))
    assert (changes.written, changes.checks) == ([], [[watched.model_id]])


def test_bir_modelin_hatasi_digerini_durdurmaz() -> None:
    broken, fine = _watched("bozuk"), _watched()
    changes = _Changes(broken, fine, broken=broken.model_id)
    asyncio.run(_run(_Source(_known(OLD, "bozuk"), _known(OLD)), _Second(), changes))
    assert changes.written == [("same",)]


def test_liste_okunamayinca_sonraki_turda_yeniden_denenir_ve_istenince_durur() -> None:
    changes = _Changes(_watched())
    source = _Source(_known(OLD), failures=1)

    async def scenario() -> None:
        stop = asyncio.Event()
        job = UpdatePrices(
            source, _Second(), changes, can_write=True, every=timedelta(milliseconds=5)
        )
        task = asyncio.create_task(job.serve(stop))
        async with asyncio.timeout(5):
            await changes.marked.wait()
            stop.set()
            await task

    asyncio.run(scenario())
    assert source.reads >= 2
