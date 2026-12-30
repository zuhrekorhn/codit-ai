"""Yöneticinin başka bir yönetici üzerinde yaptığı işlemler (ADR 0012)."""

from enum import StrEnum


class AdminChange(StrEnum):
    """İşlem geçmişindeki adı."""

    ADDED = "user.admin_added"
    REMOVED = "user.admin_removed"
    PHONE_RESET = "user.admin_phone_reset"


class ChangeOutcome(StrEnum):
    """Yarıda kalan işlemin sonucu."""

    NOT_CHANGED = "not_changed"
    # Giriş sistemi cevap vermediği için yapılıp yapılmadığına bakılamadı.
    UNKNOWN = "unknown"


class SelfRemovalError(Exception):
    """Kimse kendi yetkisini kaldıramaz. Böylece en az bir yönetici kalır."""


class SelfResetError(Exception):
    """Kimse kendi telefonunu sıfırlayamaz, yoksa o an panelin dışında kalırdı."""


class NotAnAdminError(Exception):
    """Telefonu sıfırlanacak kişi yönetici değil."""


class UserBlockedError(Exception):
    """Engelli üye yönetici yapılamaz."""


class EmailNotVerifiedError(Exception):
    """E-postasını doğrulamamış üye yönetici yapılamaz. Yeni parolası o adrese gidecek."""


class AdminChangeInProgressError(Exception):
    """O sırada başka bir yönetici işlemi sürüyor."""


class AdminChangeFailedError(Exception):
    """Giriş sistemi cevap vermediği için işlem bitmedi. Yeniden denenebilir."""
