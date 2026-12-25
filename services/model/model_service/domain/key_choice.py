"""İsteğin hangi anahtarla gideceği (ADR 0010).

Aynı sohbet hep aynı anahtarı kullanır, çünkü sağlayıcının önbelleği hesaba bağlıdır. Bunun için
kayıt tutulmaz, anahtar sohbetin kimliğinden hesaplanır. Bir anahtar eklenince ya da çıkınca
yalnızca onunla ilgili sohbetler yer değiştirir (rendezvous hashing).
"""

import hashlib
import uuid
from collections.abc import Mapping
from dataclasses import dataclass

from model_service.domain.completion import ProviderErrorKind
from model_service.domain.known_model import bare_name
from model_service.domain.provider_key import KeySlot, SavedKey, model_prefix

# Reddedilen anahtar bu kadar saniye denenmez. Anahtar yenilenince beklemeden geri döner.
KEY_REST_SECONDS = 30 * 60
# Anahtar yalnızca bir modeli açmıyorsa diğer modellerde kullanılmaya devam eder.
MODEL_REST_SECONDS = 10 * 60

# Bu hatalarda sıradaki anahtar denenir. Sağlayıcı isteği işlemeden reddetmiştir, ücret almaz.
# Hız sınırı (429) burada yoktur, başka hesaba geçmek sağlayıcının kurallarına aykırı olabilir.
KEY_ERRORS: frozenset[ProviderErrorKind] = frozenset({"key_rejected", "model_refused"})


@dataclass(frozen=True)
class KeyRoute:
    """Modeli tek bir anahtarla çağırmanın yolu."""

    # Listede kaydı olmayan anahtarda ve sahte modellerde None.
    key_id: uuid.UUID | None
    gateway_model_name: str


def key_routes(
    keys: Mapping[KeySlot, SavedKey], model_name: str, conversation_id: uuid.UUID | None
) -> list[KeyRoute]:
    """Açık anahtarlar, denenecekleri sırayla. Sohbet verilmezse sıra yuvaların sırasıdır."""
    active = sorted(
        ((slot, key) for slot, key in keys.items() if key.is_active),
        key=lambda item: item[0].number,
    )
    if conversation_id is not None:
        active.sort(key=lambda item: _score(conversation_id, item[1].id), reverse=True)
    return [KeyRoute(key.id, _gateway_name(slot, model_name)) for slot, key in active]


def _score(conversation_id: uuid.UUID, key_id: uuid.UUID) -> bytes:
    # Python'un hash() sonucu her süreçte değişir, servisin kopyaları farklı anahtar seçerdi.
    return hashlib.sha256(conversation_id.bytes + key_id.bytes).digest()


def _gateway_name(slot: KeySlot, model_name: str) -> str:
    if slot.number == 1:
        return model_name
    return f"{model_prefix(slot)}/{bare_name(model_name)}"
