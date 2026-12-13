"""Mesaj içeriğinin şifrelenmeden önceki biçimi: parça listesi (services/chat/SCHEMA.md)."""

import json

from chat_service.domain.content import Content, TextPart


def to_json(content: Content) -> bytes:
    parts = [{"type": "text", "text": part.text} for part in content]
    return json.dumps(parts, ensure_ascii=False).encode()


def from_json(body: bytes) -> Content:
    return tuple(TextPart(part["text"]) for part in json.loads(body))
