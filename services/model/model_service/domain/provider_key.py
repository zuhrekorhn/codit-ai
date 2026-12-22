"""Sağlayıcının API anahtarı ve bağlı olup olmadığı."""

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, get_args

# Anahtarı panelden girilebilen sağlayıcılar. Sahte modellerin anahtarı yok, fal media-jobs'un işi.
KeyProvider = Literal["openai", "anthropic", "google", "deepseek"]
KEY_PROVIDERS: tuple[KeyProvider, ...] = get_args(KeyProvider)

# Eğik çizgi ve iki nokta bilerek yok: LiteLLM "os.environ/AD" ya da "oidc/..." ile başlayan değeri
# anahtar saymaz, onu başka yerden okur.
_KEY = re.compile(r"[A-Za-z0-9._\-]{16,512}")


class InvalidProviderKeyError(Exception):
    """Girilen değer bir API anahtarına benzemiyor. Değer hata metnine yazılmaz."""


class ProviderKeyRejectedError(Exception):
    """Sağlayıcı anahtarı kabul etmedi."""


class ProviderUnreachableError(Exception):
    """Sağlayıcıya sorulamadı, anahtarın geçerli olup olmadığı bilinmiyor."""


@dataclass(frozen=True)
class ProviderKey:
    # repr'de yoktur, nesne yanlışlıkla log'a yazılsa da anahtar görünmez.
    value: str = field(repr=False)

    def __post_init__(self) -> None:
        if not _KEY.fullmatch(self.value):
            raise InvalidProviderKeyError


@dataclass(frozen=True)
class ProviderConnection:
    provider: KeyProvider
    is_connected: bool
    connected_at: datetime | None
