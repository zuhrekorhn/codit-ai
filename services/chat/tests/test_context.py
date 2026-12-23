"""Halkanın gösterdiği doluluk ve durum (domain/context.py)."""

from dataclasses import replace

import pytest

from chat_service.domain.context import (
    ContextView,
    SectionSize,
    StoredContext,
    TurnSize,
    view_context,
)

LONG = TurnSize(40_000, 7_500)
CHAT = StoredContext((LONG,) * 5, (), is_running=False, is_requested=False)


def test_ozetsiz_sohbetin_dolulugu_sinira_oranidir() -> None:
    # 5 x 47.500 = 237.500, sınır 475.000.
    assert view_context(CHAT) == ContextView(50, "idle", True, None)


def test_ekli_gorseller_en_fazla_on_tane_sayilir() -> None:
    photo = TurnSize(0, 0, images=5)

    # 5 görsel 30.000, 10 görsel 60.000. Fazlası modele zaten gitmez.
    views = [view_context(replace(CHAT, turns=(photo,) * count)) for count in (1, 2, 3)]

    assert [view.fullness_percent for view in views] == [6, 12, 12]


def test_kisa_sohbette_topla_ise_yaramaz() -> None:
    assert not view_context(replace(CHAT, turns=(LONG,) * 2)).can_summarize


def test_sinir_asilinca_halka_yuzde_yuzde_kalir() -> None:
    assert view_context(replace(CHAT, turns=(LONG,) * 20)).fullness_percent == 100


def test_kullanilan_ozet_dolulugu_dusurur() -> None:
    chat = replace(CHAT, sections=(SectionSize(3, 7_500, is_active=True),))

    # Özet 7.500, aynen giden üç uzun soru 120.000, kalan iki sıra 95.000.
    assert view_context(chat) == ContextView(46, "idle", False, 3)


def test_hazir_bekleyen_ozet_gosterilmez_ama_topla_onu_kullanabilir() -> None:
    chat = replace(CHAT, sections=(SectionSize(3, 7_500, is_active=False),))

    assert view_context(chat) == ContextView(50, "idle", True, None)


@pytest.mark.parametrize(
    ("turns", "is_requested", "state"),
    [(5, False, "idle"), (5, True, "summarizing"), (10, False, "summarizing")],
    ids=["sessiz hazırlık", "topla", "sohbet dolu"],
)
def test_sessiz_hazirlik_gosterilmez(turns: int, is_requested: bool, state: str) -> None:
    view = view_context(
        StoredContext((LONG,) * turns, (), is_running=True, is_requested=is_requested)
    )

    assert view.state == state
    assert view.can_summarize == (state == "idle")
