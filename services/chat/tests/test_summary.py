"""Eski bölümün yerine özetin konması (domain/summary.py). Boylar bayt."""

from chat_service.domain.content import Content, TextPart
from chat_service.domain.history import Answer, Turn
from chat_service.domain.summary import (
    SUMMARY_BYTES,
    USE_AT_BYTES,
    VERBATIM_BYTES,
    SummarySection,
    build_prompt,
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
    # Sıranın cevabı ve soru 104 bayt.
    full = USE_AT_BYTES - 104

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
