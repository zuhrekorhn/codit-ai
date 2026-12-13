"""Listelerdeki sayfa imleci. Kuralları contracts/openapi/README.md, 4. bölümde."""

import base64
import binascii
from collections.abc import Callable

from codit_platform.problems import ProblemError


def to_cursor(name: str, value: str) -> str:
    """name listenin sıralandığı alandır. Başka bir listenin imleci bu sayede reddedilir."""
    return base64.urlsafe_b64encode(f"{name}:{value}".encode()).decode()


def from_cursor[T](name: str, cursor: str, parse: Callable[[str], T]) -> T:
    """İmleci açar. parse, değer bozuksa ValueError verir ve istek 422 alır."""
    try:
        found, _, value = base64.urlsafe_b64decode(cursor.encode()).decode().partition(":")
        if found == name:
            return parse(value)
    except (binascii.Error, ValueError):
        pass
    errors = [{"field": "cursor", "code": "invalid"}]
    raise ProblemError(422, "validation_failed", extra={"errors": errors})
