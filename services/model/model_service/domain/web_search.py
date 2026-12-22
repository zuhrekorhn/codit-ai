"""Web araması: aramanın durumu ve cevabın kaynakları (ADR 0017)."""

from dataclasses import dataclass
from typing import Literal, Self
from urllib.parse import urlsplit

# Bir cevapta yapılabilecek en çok arama.
MAX_SEARCHES = 2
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


def _without_tracking(url: str) -> str:
    """OpenAI her adrese utm_source=openai ekler. Adresin kalanı bayt bayt aynı kalır."""
    address, mark, fragment = url.partition("#")
    path, _, query = address.partition("?")
    kept = "&".join(pair for pair in query.split("&") if pair and not pair.startswith("utm_"))
    return path + (f"?{kept}" if kept else "") + mark + fragment
