"""Modele gidecek geçmişin kayıtlı sıralardan hazırlanması."""

import pytest

from chat_service.domain.content import Content, TextPart
from chat_service.domain.history import (
    IMAGE_NOTE,
    Answer,
    HistoryMessage,
    MessageStatus,
    Turn,
    build_history,
    is_successful,
)
from chat_service.domain.image import ImageOptions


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


SQUARE = ImageOptions("square", "low")


def _image(status: MessageStatus, *, variant: int = 1) -> Answer:
    return Answer(variant, status, (), is_image=True)


def test_tamamlanan_gorsel_gecmise_notla_girer() -> None:
    previous = [Turn(_text("Kedi çiz"), (_image("completed"),), image=SQUARE)]

    assert build_history(previous, _text("Adını ne koyalım?")) == [
        _user("Kedi çiz"),
        HistoryMessage("assistant", (TextPart(IMAGE_NOTE),)),
        _user("Adını ne koyalım?"),
    ]


def test_basarisiz_gorsel_sonraki_soruya_yapismaz() -> None:
    previous = [
        Turn(_text("Soru 1"), (_answer("Cevap 1"),)),
        Turn(_text("Kedi çiz"), (_image("failed"),), image=SQUARE),
    ]

    assert build_history(previous, _text("Fransa'nın başkenti?")) == [
        _user("Soru 1"),
        _assistant("Cevap 1"),
        _user("Fransa'nın başkenti?"),
    ]


def test_bekleyen_cevapsiz_soru_gorselin_ustunden_sonraki_soruya_gecer() -> None:
    previous = [
        Turn(_text("Soru 1"), (_answer("", status="failed"),)),
        Turn(_text("Kedi çiz"), (_image("failed"),), image=SQUARE),
    ]

    assert build_history(previous, _text("Soru 2")) == [_user("Soru 1", "\n\nSoru 2")]


def test_yeniden_olusturulan_gorselin_biri_tamamlandiysa_gecmise_girer() -> None:
    answers = (_image("failed", variant=2), _image("completed", variant=1))
    previous = [Turn(_text("Kedi çiz"), answers, image=SQUARE)]

    assert build_history(previous, _text("Devam"))[1] == HistoryMessage(
        "assistant", (TextPart(IMAGE_NOTE),)
    )


def test_gorselde_basari_metne_degil_duruma_bakar() -> None:
    assert is_successful("completed", (), is_image=True)
    assert not is_successful("failed", (), is_image=True)
    assert not is_successful("completed", ())


def test_yaziyla_istenen_gorselin_tarifi_notla_birlikte_girer() -> None:
    drawn = Answer(1, "completed", _text("Karda oturan kedi"), is_image=True)

    history = build_history([Turn(_text("Kedi çiz"), (drawn,), image=SQUARE)], _text("Güzel"))

    assert history[1] == _assistant(f"{IMAGE_NOTE}\n[Görselin tarifi: Karda oturan kedi]")
