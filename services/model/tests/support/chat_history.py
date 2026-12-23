"""Testlerin modele gönderdiği geçmiş."""

from model_service.domain.message import ChatMessage


def history(*texts: str) -> list[ChatMessage]:
    """Soru ve cevaplar sırayla, ilki soru."""
    return [
        ChatMessage("assistant" if position % 2 else "user", text)
        for position, text in enumerate(texts)
    ]
