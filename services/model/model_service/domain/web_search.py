"""Web araması: aramanın durumu ve cevabın kaynakları (ADR 0017)."""

from dataclasses import dataclass
from typing import Literal, Self
from urllib.parse import urlsplit

from model_service.domain.pricing import SEARCH_PROMPT_TOKENS

# Bir cevapta yapılabilecek en çok arama.
MAX_SEARCHES = 2
# Rezervde aramalar için ayrılan giriş: sonuçların metni ve promptun arama bölümü.
SEARCH_INPUT_TOKENS = MAX_SEARCHES * 8_000 + SEARCH_PROMPT_TOKENS
# Arama aracı açıkken sağlayıcının her isteğe eklediği giriş ve bir aramanın getirdiği metin.
# 22 Aralık 2026'da GPT-6 Luna ile ölçtüm. Yalnızca sayısı gelmeyen cevabın tahmininde kullanılır.
SEARCH_TOOL_TOKENS = 4_400
SEARCH_RESULT_TOKENS = 4_000
# Bir cevapta gösterilen en çok kaynak.
MAX_SOURCES = 20
MAX_URL_LENGTH = 2048
MAX_TITLE_LENGTH = 300


@dataclass(frozen=True)
class SearchStep:
    """Aramanın yeni durumu. Aranan metin burada yoktur, kullanıcının mesajından türer.

    done ve is_billed: arama bitti ve ücreti alındı. Sayfa açmak da done olur, ama ücretsizdir.
    failed: arama sonuç vermedi, model onsuz devam eder.
    """

    status: Literal["started", "done", "failed"]
    is_billed: bool = False


@dataclass(frozen=True)
class WebSource:
    """Cevabın dayandığı web sayfası. Adresi ve başlığı süzülmüştür."""

    url: str
    title: str

    @classmethod
    def of(cls, url: str, title: str) -> Self | None:
        """Tıklanması güvenli olmayan ya da çok uzun adreste None.

        Adresi sağlayıcı verir, ama sayfayı kimin yazdığı bilinmez. Kullanıcı adı taşıyan adres
        (https://banka.com@kotu.com) gideceği siteyi gizlediği için alınmaz.
        """
        url = _without_tracking(url)
        if len(url) > MAX_URL_LENGTH or not url.isprintable() or " " in url:
            return None
        try:
            parts = urlsplit(url)
            host = parts.hostname
        except ValueError:
            return None
        if parts.scheme not in ("http", "https") or not host or "@" in parts.netloc:
            return None
        title = " ".join(title.split())[:MAX_TITLE_LENGTH]
        return cls(url, title or host[:MAX_TITLE_LENGTH])


class SearchLog:
    """Bir cevaptaki aramaları ve kaynakları akış sürerken toplar."""

    def __init__(self) -> None:
        self.started = 0
        self.billed = 0
        self._ended = 0
        # Sözlük hem sırayı korur hem aynı adresi bir kez tutar.
        self._sources: dict[str, WebSource] = {}

    @property
    def unfinished(self) -> int:
        """Sonucu gelmemiş aramalar. Ücretlerinin alınıp alınmadığı bilinmez."""
        return max(self.started - self._ended, 0)

    @property
    def sources(self) -> tuple[WebSource, ...]:
        return tuple(self._sources.values())[:MAX_SOURCES]

    def add_step(self, step: SearchStep) -> None:
        if step.status == "started":
            self.started += 1
            return
        self._ended += 1
        self.billed += step.is_billed

    def add_source(self, source: WebSource) -> None:
        self._sources.setdefault(source.url, source)


def _without_tracking(url: str) -> str:
    """OpenAI her adrese utm_source=openai ekler. Adresin kalanı bayt bayt aynı kalır."""
    address, mark, fragment = url.partition("#")
    path, _, query = address.partition("?")
    kept = "&".join(pair for pair in query.split("&") if pair and not pair.startswith("utm_"))
    return path + (f"?{kept}" if kept else "") + mark + fragment
