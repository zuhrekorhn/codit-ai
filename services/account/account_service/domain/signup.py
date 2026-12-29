"""Kimin yeni üye olabileceği: herkes ya da yalnızca belirli e-posta alan adları."""

import re
from dataclasses import dataclass
from enum import StrEnum

MAX_DOMAINS = 20
# En az bir nokta, her parçası en fazla 63 karakter.
_LABEL = "[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?"
_DOMAIN = re.compile(rf"(?=.{{4,253}}\Z){_LABEL}(\.{_LABEL})+")


class SignupNotAllowedError(Exception):
    """Kişinin e-postası üyeliğe açık alan adlarından birinde değil."""


class OpenTo(StrEnum):
    EVERYONE = "everyone"
    DOMAINS = "domains"


@dataclass(frozen=True)
class SignupRule:
    open_to: OpenTo
    # ASCII hali, sıralı. Herkese açıkken de saklanır ki yeniden kısıtlarken yazılmasın.
    domains: tuple[str, ...] = ()

    def allows(self, email: str) -> bool:
        """Alan adı tam eşleşmeli: codit.com yazılıysa ekip.codit.com kabul edilmez."""
        if self.open_to is OpenTo.EVERYONE:
            return True
        _, at, domain = email.rpartition("@")
        return bool(at) and normalize_domain(domain) in self.domains


def normalize_domain(text: str) -> str | None:
    """Alan adının karşılaştırılan hali: küçük harf ve ASCII. Alan adı değilse None."""
    typed = text.strip().lower()
    try:
        domain = typed.encode("idna").decode("ascii")
        # Dönüşüm bazı harfleri başka harfe çevirir: straße.de, strasse.de olur. İkisi ayrı alan
        # adıdır, birinin sahibi diğerinin yerine geçmesin.
        if domain != typed and domain.encode("ascii").decode("idna") != typed:
            return None
    except UnicodeError:
        return None
    return domain if _DOMAIN.fullmatch(domain) else None
