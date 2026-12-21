"""Görselli sohbetlerin günlük karşılaştırması (application/reconcile_media.py), sahte media-jobs
listesi ve sahte sohbet kayıtlarıyla."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from chat_service.application.reconcile_media import (
    CHECKED_AFTER,
    MAX_REPUBLISHED,
    ReconcileMediaConversations,
)
from chat_service.ports.media_conversations import (
    MediaConversation,
    MediaConversationPage,
    MediaJobsUnavailableError,
)

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 21, 12, tzinfo=UTC)


class Media:
    """media-jobs'un listesi, page_size'lık sayfalarla."""

    def __init__(self, items: list[MediaConversation], *, page_size: int = 500) -> None:
        self.items = items
        self.page_size = page_size
        self.asked: list[datetime] = []
        self.failing = False

    async def page(self, created_before: datetime, cursor: str | None) -> MediaConversationPage:
        if self.failing:
            raise MediaJobsUnavailableError
        self.asked.append(created_before)
        start = int(cursor or 0)
        end = start + self.page_size
        return MediaConversationPage(
            self.items[start:end], str(end) if end < len(self.items) else None
        )


class Records:
    def __init__(self, kept: list[MediaConversation]) -> None:
        self.kept = set(kept)
        self.republished: list[MediaConversation] = []

    async def existing(self, conversations: list[MediaConversation]) -> set[MediaConversation]:
        return self.kept & set(conversations)

    async def republish(self, conversations: list[MediaConversation]) -> None:
        self.republished += conversations


def _conversations(count: int) -> list[MediaConversation]:
    return [MediaConversation(uuid.uuid4(), uuid.uuid4()) for _ in range(count)]


def _reconcile(
    media: Media, records: Records, *, republish: bool = True, **options: int
) -> ReconcileMediaConversations:
    return ReconcileMediaConversations(
        media, records, republish=republish, now=lambda: NOW, **options
    )


async def test_chatte_olmayan_sohbet_icin_olay_yeniden_yayinlanir() -> None:
    kept, missing = _conversations(3), _conversations(1)
    media, records = Media(kept + missing), Records(kept)

    assert await _reconcile(media, records)() is True

    assert records.republished == missing
    # Yeni sohbet chat'te henüz yazılmamış olabilir, bu yüzden bir gün öncesi sorulur.
    assert media.asked == [NOW - CHECKED_AFTER]


async def test_ayar_kapaliyken_yalnizca_sayilir(caplog: pytest.LogCaptureFixture) -> None:
    kept, missing = _conversations(3), _conversations(1)
    records = Records(kept)
    caplog.set_level(logging.INFO)

    assert await _reconcile(Media(kept + missing), records, republish=False)() is True

    assert records.republished == []
    found = [r for r in caplog.records if r.message == "media.missing_conversations"]
    assert [(r.__dict__["missing"], r.__dict__["listed"]) for r in found] == [(1, 4)]


async def test_sohbetlerin_yarisindan_fazlasi_eksikse_durur(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Yedekten dönmüş bir chat veritabanı böyle görünür. Olay yayınlansaydı yaşayan sohbetlerin
    # görselleri silinirdi.
    kept = _conversations(9)
    records = Records(kept)

    assert await _reconcile(Media(kept + _conversations(11)), records)() is True

    assert records.republished == []
    stopped = [r for r in caplog.records if r.message == "media.reconcile_stopped"]
    assert [r.levelname for r in stopped] == ["ERROR"]


async def test_az_sohbette_oran_freni_calismaz() -> None:
    missing = _conversations(2)
    records = Records(_conversations(0))

    assert await _reconcile(Media(missing), records)() is True

    assert records.republished == missing


async def test_bir_turda_en_fazla_ust_sinir_kadar_yayinlanir() -> None:
    kept, missing = _conversations(5), _conversations(3)
    records = Records(kept)

    assert await _reconcile(Media(kept + missing), records, max_republished=2)() is True

    assert records.republished == missing[:2]
    assert MAX_REPUBLISHED == 100


async def test_sayfalar_sonuna_kadar_okunur() -> None:
    kept, missing = _conversations(4), _conversations(1)
    records = Records(kept)

    assert await _reconcile(Media(kept + missing, page_size=2), records)() is True

    assert records.republished == missing


async def test_media_jobs_cevap_vermezse_tur_basarisiz_biter() -> None:
    media = Media(_conversations(1))
    media.failing = True
    records = Records([])

    assert await _reconcile(media, records)() is False
    assert records.republished == []


def test_bir_gun_oncesi_sorulur() -> None:
    assert timedelta(days=1) == CHECKED_AFTER
