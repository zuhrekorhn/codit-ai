"""Şifreleme anahtarlarını değiştiren komut (ADR 0009). Adımları README'nin "Anahtar değiştirme"
bölümünde.

    python -m chat_service.rotate_keys data-key
    python -m chat_service.rotate_keys master-key
"""

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence

from codit_platform.db import create_engine
from codit_platform.log import configure_logging

from chat_service.adapters.data_keys import rewrap_data_keys, rotate_data_key
from chat_service.adapters.env_master_key import EnvMasterKey
from chat_service.config import ChatKeySettings

logger = logging.getLogger(__name__)


async def _run(which: str, settings: ChatKeySettings) -> None:
    master_key = EnvMasterKey(settings.master_keys)
    engine = create_engine(settings.database_url.get_secret_value())
    try:
        if which == "data-key":
            key_id = await rotate_data_key(engine, master_key)
            logger.info("data_key.rotated", extra={"data_key_id": key_id})
        else:
            count = await rewrap_data_keys(engine, master_key)
            logger.info("data_keys.rewrapped", extra={"count": count})
    finally:
        await engine.dispose()


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m chat_service.rotate_keys")
    parser.add_argument(
        "which",
        choices=["data-key", "master-key"],
        help="data-key: yeni mesajlar için yeni anahtar. master-key: veri anahtarlarını"
        " CHAT_MASTER_KEYS'teki ilk ana anahtarla yeniden kilitler.",
    )
    which = parser.parse_args(argv).which
    settings = ChatKeySettings()
    configure_logging(service="chat-rotate-keys", level=settings.log_level)
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    asyncio.run(_run(which, settings), loop_factory=factory)


if __name__ == "__main__":
    main()
