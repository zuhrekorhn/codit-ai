"""Modele gidecek geçmişin kayıtlı sıralardan hazırlanması."""

import pytest

from chat_service.domain.content import Content, TextPart
from chat_service.domain.history import Answer, HistoryMessage, MessageStatus, Turn, build_history


def _text(*texts: str) -> Content:
    return tuple(TextPart(text) for text in texts)


def _answer(text: str, *, variant: int = 1, status: MessageStatus = "completed") -> Answer:
    return Answer(variant, status, _text(text) if text else ())


def _user(*texts: str) -> HistoryMessage:
    return HistoryMessage("user", _text(*texts))


def _assistant(text: str) -> HistoryMessage:
    return HistoryMessage("assistant", _text(text))


def test_ilk_mesajda_gecmis_yalnizca_sorudur() -> None:
    assert build_history([], _text("Merhaba")) == [_user("Merhaba")]


def test_onceki_siralar_eskiden_yeniye_gider() -> None:
    previous = [
        Turn(_text("Soru 1"), (_answer("Cevap 1"),)),
        Turn(_text("Soru 2"), (_answer("Cevap 2"),)),
    ]

    assert build_history(previous, _text("Soru 3")) == [
        _user("Soru 1"),
        _assistant("Cevap 1"),
        _user("Soru 2"),
        _assistant("Cevap 2"),
        _user("Soru 3"),
    ]


def test_en_buyuk_basarili_surum_gider() -> None:
    answers = (
        _answer("Yarım kalan", variant=3, status="failed"),
        _answer("İkinci", variant=2),
        _answer("Birinci", variant=1),
    )

    history = build_history([Turn(_text("Soru"), answers)], _text("Devam"))

    assert history[1] == _assistant("İkinci")


def test_durdurulan_cevabin_gelen_kismi_gider() -> None:
    answers = (_answer("Yarım", status="cancelled"),)

    history = build_history([Turn(_text("Soru"), answers)], _text("Devam"))

    assert history[1] == _assistant("Yarım")


@pytest.mark.parametrize(
    "answers",
    [
        (),
        (_answer("Yarım", status="failed"),),
        (_answer("", status="cancelled"),),
        (_answer(" \n", status="completed"),),
    ],
    ids=["cevap-yok", "hatali", "metinsiz-durdurulan", "yalnizca-bosluk"],
)
def test_cevapsiz_soru_sonraki_soruyla_birlesir(answers: tuple[Answer, ...]) -> None:
    previous = [
        Turn(_text("Soru 1"), (_answer("Cevap 1"),)),
        Turn(_text("Soru 2"), answers),
    ]

    assert build_history(previous, _text("Soru 3")) == [
        _user("Soru 1"),
        _assistant("Cevap 1"),
        _user("Soru 2", "\n\nSoru 3"),
    ]


def test_art_arda_cevapsiz_sorularin_hepsi_birlesir() -> None:
    previous = [Turn(_text("Soru 1"), ()), Turn(_text("Soru 2", "Ek"), ())]

    assert build_history(previous, _text("Soru 3")) == [
        _user("Soru 1", "\n\nSoru 2", "Ek", "\n\nSoru 3")
    ]
