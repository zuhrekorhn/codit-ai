"""Uzun sohbetin modele sığacak kadar kısaltılması (contracts/openapi/model.yaml, History)."""

from collections.abc import Sequence

from model_service.domain.pricing import estimate_input_tokens, estimate_message_tokens


class ContextTooLongError(Exception):
    """Son soru ve en uzun cevap, modelin bağlam penceresine tek başına bile sığmıyor."""


def messages_to_drop(texts: Sequence[str], max_input_tokens: int) -> int:
    """Geçmiş sınıra sığsın diye baştan kaç mesajın çıkacağını söyler.

    Soru ve cevabı birlikte çıkar, yoksa modele art arda iki soru giderdi. Son soru hep kalır.
    """
    total = estimate_input_tokens(texts)
    dropped = 0
    while total > max_input_tokens:
        if dropped + 2 >= len(texts):
            raise ContextTooLongError
        total -= sum(estimate_message_tokens(text) for text in texts[dropped : dropped + 2])
        dropped += 2
    return dropped
