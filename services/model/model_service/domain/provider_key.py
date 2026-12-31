"""Sağlayıcının API anahtarı ve bağlı olup olmadığı."""

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, get_args

# Anahtarı panelden girilebilen sağlayıcılar. Sahte modellerin anahtarı yok, fal media-jobs'un işi.
KeyProvider = Literal["openai", "anthropic", "google", "deepseek"]
KEY_PROVIDERS: tuple[KeyProvider, ...] = get_args(KeyProvider)

# Bir sağlayıcının en çok bu kadar anahtarı olur. Her birinin LiteLLM'de kendi yuvası vardır
# (infra/litellm/config.prod.yaml).
KEY_SLOTS = (1, 2, 3)
MAX_NAME_LENGTH = 40

# Eğik çizgi ve iki nokta bilerek yok: LiteLLM "os.environ/AD" ya da "oidc/..." ile başlayan değeri
# anahtar saymaz, onu başka yerden okur.
_KEY = re.compile(r"[A-Za-z0-9._\-]{16,512}")


class InvalidProviderKeyError(Exception):
    """Girilen değer bir API anahtarına benzemiyor. Değer hata metnine yazılmaz."""


class ProviderKeyRejectedError(Exception):
    """Sağlayıcı anahtarı kabul etmedi."""


class ProviderUnreachableError(Exception):
    """Sağlayıcıya sorulamadı, anahtarın geçerli olup olmadığı bilinmiyor."""


class ProviderKeysFullError(Exception):
    """Sağlayıcının bütün yuvaları dolu."""


class ProviderKeyNameTakenError(Exception):
    """Sağlayıcının bu adda başka bir anahtarı var."""


class ProviderKeyAlreadySavedError(Exception):
    """Aynı anahtar sağlayıcının başka bir yuvasında kayıtlı."""


class ProviderKeyNotFoundError(Exception):
    """Sağlayıcının bu kimlikte bir anahtarı yok."""


@dataclass(frozen=True)
class KeySlot:
    provider: KeyProvider
    number: int


def model_prefix(slot: KeySlot) -> str:
    """Yuvadaki anahtarla çağrılan modelin LiteLLM'deki öneki (infra/litellm/config.prod.yaml)."""
    name = "gemini" if slot.provider == "google" else slot.provider
    return name if slot.number == 1 else f"{name}-{slot.number}"


@dataclass(frozen=True)
class ProviderKey:
    # repr'de yoktur, nesne yanlışlıkla log'a yazılsa da anahtar görünmez.
    value: str = field(repr=False)

    def __post_init__(self) -> None:
        if not _KEY.fullmatch(self.value):
            raise InvalidProviderKeyError


@dataclass(frozen=True)
class KeyChanges:
    """Tek bir anahtarın değişikliği. None verilen alan değişmez."""

    name: str | None = None
    key: ProviderKey | None = None
    is_active: bool | None = None


@dataclass(frozen=True)
class SavedKey:
    """Kayıtlı anahtarın bilgisi. Anahtarın kendisi burada yoktur."""

    id: uuid.UUID
    name: str
    saved_at: datetime | None
    is_active: bool
    # Sağlayıcı son denemede anahtarı reddetti, istekler bir süre ona gitmez.
    is_refused: bool = False


@dataclass(frozen=True)
class KeyAccess:
    """Bir anahtarın katalogdaki modelleri."""

    key_id: uuid.UUID
    # Sağlayıcının bu anahtara açtığı modeller.
    opened: tuple[uuid.UUID, ...]
    # Yöneticinin bu anahtarda kapattığı modeller.
    closed: tuple[uuid.UUID, ...]


@dataclass(frozen=True)
class ProviderConnection:
    provider: KeyProvider
    keys: tuple[SavedKey, ...]

    @property
    def is_connected(self) -> bool:
        return bool(self.keys)

    @property
    def connected_at(self) -> datetime | None:
        return max((key.saved_at for key in self.keys if key.saved_at), default=None)
