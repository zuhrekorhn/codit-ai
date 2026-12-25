"""Kullanım senaryosu: görsel isteğini reddeden anahtarı dinlendirir.

Görsel isteğini media-jobs gönderir, anahtarın reddedildiğini model kendisi göremez. O görsel tekrar
edilmez, sonraki görsel başka bir anahtarla gider.
"""

import uuid

from model_service.application.choose_key import KeyChooser
from model_service.domain.completion import ProviderError, ProviderErrorKind
from model_service.domain.key_choice import KeyRoute

# Anahtarın kendisi geçersiz ya da hesabın bakiyesi yok. Diğer kodlarda (403, 404) anahtar yalnızca
# bu modeli açmıyordur.
_KEY_REJECTED = frozenset({401, 402})


class ReportMediaKey:
    def __init__(self, keys: KeyChooser) -> None:
        self._keys = keys

    async def __call__(self, key_id: uuid.UUID, gateway_model_name: str, status: int) -> None:
        kind: ProviderErrorKind = "key_rejected" if status in _KEY_REJECTED else "model_refused"
        await self._keys.failed(
            KeyRoute(key_id, gateway_model_name),
            ProviderError(str(status), kind, may_be_billed=False),
        )
