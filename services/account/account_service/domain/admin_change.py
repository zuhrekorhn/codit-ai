"""Yöneticinin başka bir yönetici üzerinde yaptığı işlemler (ADR 0012)."""

from enum import StrEnum


class AdminChange(StrEnum):
    """İşlem geçmişindeki adı."""

    REMOVED = "user.admin_removed"


class ChangeOutcome(StrEnum):
    """Yarıda kalan işlemin sonucu."""

    NOT_CHANGED = "not_changed"
    # Giriş sistemi cevap vermediği için yapılıp yapılmadığına bakılamadı.
    UNKNOWN = "unknown"


class SelfRemovalError(Exception):
    """Kimse kendi yetkisini kaldıramaz. Böylece en az bir yönetici kalır."""


class AdminChangeInProgressError(Exception):
    """O sırada başka bir yönetici işlemi sürüyor."""


class AdminChangeFailedError(Exception):
    """Giriş sistemi cevap vermediği için işlem bitmedi. Yeniden denenebilir."""
