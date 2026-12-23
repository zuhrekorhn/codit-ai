"""Eski bölümün yerine özetin konması (domain/summary.py). Boylar bayt."""

import uuid
from dataclasses import replace

from chat_service.domain.content import Content, TextPart
from chat_service.domain.history import ATTACHED_NOTE, Answer, AttachedImage, Turn
from chat_service.domain.summary import (
    SUMMARY_BYTES,
    USE_AT_BYTES,
    VERBATIM_BYTES,
    SummarySection,
    build_prompt,
    may_need_summary,
    sections_to_summarize,
)

SHORT = "a" * 100


def _content(text: str) -> Content:
    return (TextPart(text),)


def _turn(question: str = SHORT, answer: str = SHORT) -> Turn:
    return Turn(_content(question), (Answer(1, "completed", _content(answer)),))


def _section(from_seq: int, to_seq: int, text: str = "", *, active: bool = True) -> SummarySection:
    return SummarySection(from_seq, to_seq, text or f"Özet {from_seq}", active)


def _code(lines: int, name: str = "x") -> str:
    return "```python\n" + f"{name} = 1\n" * lines + "```"


def test_ozet_yoksa_sohbetin_tamami_gider() -> None:
    prompt = build_prompt([_turn(), _turn()], _content("Soru"), ())

    assert (len(prompt.messages), prompt.summary, prompt.activates_to) == (5, None, None)


def test_ozetlenen_siralar_gitmez_yerine_ozetleri_gider() -> None:
    turns = [_turn("bir"), _turn("iki"), _turn("üç")]

    prompt = build_prompt(turns, _content("Soru"), [_section(1, 1), _section(2, 2)])

    assert [message.content[0].text for message in prompt.messages] == ["üç", SHORT, "Soru"]
    assert prompt.summary == "Özet 1\n\n--- Sonraki bölüm ---\nÖzet 2"


def test_hazir_ozet_sohbet_dolana_kadar_bekler() -> None:
    ready = [_section(1, 1, active=False)]
    # Sıranın cevabı ve soru 104 bayt, üç mesajın payı 60 bayt.
    full = USE_AT_BYTES - 164

    waiting = build_prompt([_turn("a" * full)], _content("Soru"), ready)
    used = build_prompt([_turn("a" * (full + 1))], _content("Soru"), ready)

    assert (waiting.summary, waiting.activates_to, len(waiting.messages)) == (None, None, 3)
    assert used.summary is not None
    assert (used.activates_to, len(used.messages)) == (1, 1)


def test_araya_giren_uzun_soru_hazir_ozeti_hemen_kullandirir() -> None:
    turns = [_turn("a" * 370_000), _turn()]

    prompt = build_prompt(turns, _content("b" * 110_000), [_section(1, 1, active=False)])

    assert (prompt.activates_to, len(prompt.messages)) == (1, 3)


def test_uzun_metin_ve_kod_aynen_gider() -> None:
    text = "u" * 3_301
    turns = [
        _turn(text, f"Kod bu:\n{_code(10, 'cevap')}"),
        _turn(f"Bak:\n{_code(10, 'soru')}", _code(9, "kisa")),
        _turn("u" * 3_300),
    ]

    summary = build_prompt(turns, _content("Soru"), [_section(1, 3)]).summary

    assert summary == "\n\n".join(
        [
            "Özet 1",
            "## Aynen saklanan içerik",
            f"KULLANICININ GÖNDERDİĞİ METİN:\n{text}",
            f"ASİSTANIN YAZDIĞI KOD:\n{_code(10, 'cevap')}",
            f"KULLANICININ KODU:\n{_code(10, 'soru')}",
        ]
    )


def test_yer_kalmazsa_en_eski_metin_gitmez() -> None:
    half = VERBATIM_BYTES // 2
    turns = [_turn("1" * half), _turn("2" * (half - 1_000)), _turn("3" * (half - 1_000))]

    summary = build_prompt(turns, _content("Soru"), [_section(1, 1), _section(2, 3)]).summary

    assert summary is not None
    assert ("111" in summary, "222" in summary, "333" in summary) == (False, True, True)
    # Metni gitmese de özeti gider.
    assert "Özet 1" in summary


def test_ozetler_sinirini_asarsa_en_eskisi_gitmez() -> None:
    long = SUMMARY_BYTES // 2
    sections = [
        _section(1, 1, "1" * 10),
        _section(2, 2, "2" * long),
        _section(3, 3, "3" * long),
    ]

    summary = build_prompt([_turn()] * 3, _content("Soru"), sections).summary

    assert summary is not None
    assert (summary[0], summary[-1], "1" in summary) == ("2", "3", False)


# Özetlenecek bölümler


def _long(name: str = "u", size: int = 40_000) -> Turn:
    return _turn(name * size, "tamam")


def _ranges(turns: list[Turn], sections: list[SummarySection]) -> list[tuple[int, int]]:
    found = sections_to_summarize(turns, sections)
    return [(section.from_seq, section.to_seq) for section in found]


def test_kisa_sohbette_ozetlenecek_bolum_yoktur() -> None:
    turns = [_long(size=100_000)] * 3

    assert not may_need_summary(turns)
    assert _ranges(turns, []) == []


def test_son_siralar_aynen_kalir() -> None:
    # Son iki sıra 66 KB'ı doldurur.
    assert _ranges([_long()] * 10, []) == [(number, number) for number in range(1, 9)]


def test_kisa_siralar_ayni_bolumde_toplanir_dolmayan_bolum_bekler() -> None:
    # Her sıra 10.005 bayt. Son 7 sıra kalır, 33 sıranın 32'si dörderli bölünür.
    turns = [_long(size=10_000)] * 40

    assert _ranges(turns, []) == [(start, start + 3) for start in range(1, 33, 4)]


def test_ozetlenenlerden_sonrasi_ozetlenir() -> None:
    done = [_section(1, 2, active=False)]

    # Uzun metinler aynen gittiği için sohbet hâlâ uzundur.
    assert _ranges([_long()] * 11, done)[0] == (3, 3)


def test_hazir_ozetlerle_kisalan_sohbet_yeniden_ozetlenmez() -> None:
    done = [_section(1, 8, active=False)]

    assert _ranges([_long()] * 10, done) == []


def test_bir_seferde_en_fazla_on_iki_bolum_ozetlenir() -> None:
    assert len(_ranges([_long()] * 30, [])) == 12


def test_bolum_cevapsiz_soruyu_da_tasir() -> None:
    unanswered = Turn(_content("u" * 40_000), (Answer(1, "failed", ()),))

    (first, *_) = sections_to_summarize([unanswered, *[_long()] * 9], [])

    assert [message.role for message in first.messages] == ["user"]


def test_cok_kisa_mesajlarin_payi_da_sayilir() -> None:
    # Metinler 440 KB, 4.000 mesajın payı 80 KB. Pay sayılmasaydı özet kullanılmazdı.
    turns = [_turn("a" * 110, "b" * 110)] * 2_000

    assert build_prompt(turns, _content("Soru"), [_section(1, 9, active=False)]).activates_to == 9


def test_ekli_gorsel_de_yer_tutar() -> None:
    ready = [_section(1, 1, active=False)]
    photo = AttachedImage(uuid.uuid4(), 640, 480)
    # Sıranın cevabı ve soru 104 bayt, üç mesajın payı 60 bayt, görsel 6.000 bayt.
    full = USE_AT_BYTES - 6_164

    waiting = build_prompt([_turn("a" * full)], _content("Soru"), ready, (photo,))
    used = build_prompt([_turn("a" * (full + 1))], _content("Soru"), ready, (photo,))

    assert (waiting.activates_to, used.activates_to) == (None, 1)
    assert used.messages[-1].attached == (photo,)


def test_ozetlenecek_bolumde_gorselin_yerinde_not_vardir() -> None:
    photo = AttachedImage(uuid.uuid4(), 640, 480)
    turns = [replace(_long(), attached=(photo,)), *(_long() for _ in range(10))]

    first, *_ = sections_to_summarize(turns, ())

    assert first.messages[0].attached == ()
    assert first.messages[0].content[-1].text == f"\n\n{ATTACHED_NOTE}"
