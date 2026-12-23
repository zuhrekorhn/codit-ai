"""Yönlendiricinin mesaj hakkında söyledikleri (ADR 0018)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class TaskGuess:
    """Mesajın görev türü ve onu tahmin eden yöntem. Model seçimini değiştirmez, kaydedilir."""

    task_type: str | None = None
    classifier_version: str = "none"


NO_GUESS = TaskGuess()


@dataclass(frozen=True)
class Route:
    # Çizilecek görselin tarifi. None: mesaj görsel istemiyor.
    drawing: str | None = None
    task: TaskGuess = NO_GUESS


NO_ROUTE = Route()
