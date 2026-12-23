"""Mesaja eklenen görsel: ölçüden token hesabı ve modele giden not."""

import pytest

from model_service.domain.message import (
    UNREADABLE_NOTE,
    UNSEEN_NOTE,
    ChatMessage,
    InputImage,
    readable,
)

READ = InputImage(640, 480, "image/png", "QUJD")
UNREAD = InputImage(640, 480, "image/png")


@pytest.mark.parametrize(
    ("width", "height", "tokens"),
    [
        # Gerçek modelin saydığı değerler (ADR 0021).
        (512, 512, 307),
        (1024, 1024, 1_228),
        (4096, 512, 2_457),
        (2048, 2048, 3_000),
        # Yarım kareler tam sayılır: 2 x 1 kare.
        (33, 1, 2),
    ],
)
def test_token_olcuden_hesaplanir(width: int, height: int, tokens: int) -> None:
    assert InputImage(width, height, "image/png").measured_tokens == tokens


def test_okunabilen_gorsel_oldugu_gibi_gider() -> None:
    message = ChatMessage("user", "Bu ne?", (READ,))

    assert readable([message], can_see=True) == [message]


def test_acilamayan_gorselin_yerine_not_gider_digeri_kalir() -> None:
    (sent,) = readable([ChatMessage("user", "Bu ne?", (READ, UNREAD))], can_see=True)

    assert sent == ChatMessage("user", f"Bu ne?\n\n{UNREADABLE_NOTE}", (READ,))


def test_goremeyen_modele_yalnizca_not_gider() -> None:
    (sent,) = readable([ChatMessage("user", "", (READ,))], can_see=False)

    assert sent == ChatMessage("user", UNSEEN_NOTE)


def test_gorselin_icerigi_yazdirilinca_gorunmez() -> None:
    assert "QUJD" not in repr(ChatMessage("user", "Bu ne?", (READ,)))
