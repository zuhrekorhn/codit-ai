"""Bot kontrolünün cevabını Cloudflare'de doğrular (ports/trials.py'deki BotCheck).

Belgesi: https://developers.cloudflare.com/turnstile/get-started/server-side-validation/
Ziyaretçinin IP'si gönderilmez, doğrulama için zorunlu değil.
"""

import logging
import uuid

from codit_platform.http_client import ServiceClient, ServiceUnavailableError
from pydantic import SecretStr

logger = logging.getLogger(__name__)

TURNSTILE_URL = "https://challenges.cloudflare.com"
PATH = "/turnstile/v0/siteverify"
# Sorun ziyaretçide değil, bizde ya da Cloudflare'de. Ziyaretçi bot sayılmaz.
_OUR_FAULT = {"missing-input-secret", "invalid-input-secret", "bad-request", "internal-error"}


class TurnstileBotCheck:
    def __init__(self, cloudflare: ServiceClient, secret: SecretStr) -> None:
        self._cloudflare = cloudflare
        self._secret = secret

    async def passes(self, answer: str) -> bool:
        form = {
            "secret": self._secret.get_secret_value(),
            "response": answer,
            # Cevap tek kullanımlıktır. Bu kimlik, ağ hatasından sonraki tekrarı geçerli kılar.
            "idempotency_key": str(uuid.uuid4()),
        }
        response = await self._cloudflare.post(PATH, data=form)
        try:
            result = response.json()
        except ValueError:
            result = {}
        if result.get("success") is True:
            return True
        errors = set(result.get("error-codes", []))
        if not errors or errors & _OUR_FAULT:
            logger.error("turnstile.unusable", extra={"errors": ",".join(sorted(errors))})
            raise ServiceUnavailableError(self._cloudflare.service)
        return False
