"""Mesaj içeriğinin şifrelenmeden önceki biçimi: parça listesi (services/chat/SCHEMA.md)."""

import dataclasses
import json

from chat_service.domain.content import Content, TextPart, WebSearch, WebSource


def to_json(content: Content, web_search: WebSearch | None = None) -> bytes:
    parts = [{"type": "text", "text": part.text} for part in content]
    if web_search is not None:
        parts.append({"type": "web_search", **dataclasses.asdict(web_search)})
    return json.dumps(parts, ensure_ascii=False).encode()


def from_json(body: bytes) -> Content:
    """Yalnızca metin. Modele giden geçmiş de bunu okur, kaynaklar ona girmez."""
    return tuple(TextPart(part["text"]) for part in json.loads(body) if part["type"] == "text")


def web_search_from_json(body: bytes) -> WebSearch | None:
    for part in json.loads(body):
        if part["type"] == "web_search":
            return WebSearch(tuple(WebSource(**source) for source in part["sources"]))
    return None
