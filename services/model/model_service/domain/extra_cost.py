"""Kullanıcıdan alınmayan ek tutar: başarısız denemeler ve görünmeyen düşünme.

Sağlayıcı bu istekler için token sayısı göndermez, o yüzden tutar her zaman tahmindir. Notların
anlamları contracts/events/README.md'de, "Maliyet notları" bölümündedir. Tutarlar USD mikro-cent.
"""

import copy
from typing import Literal, Self, get_args

from model_service.domain.pricing import TokenPrice, token_cost
from model_service.domain.selection import ReasoningEffort
from model_service.domain.usage import TokenUsage

CostNote = Literal[
    "counted_text", "hidden_thinking", "no_usage_reported", "failed_attempt", "cost_unknown"
]

# Biten bir cevabın ortalama düşünme token'ı. Değerler tr-general-v1 sınavından geldi: low 200'er,
# medium 15 soruyla ölçüldü. Ortanca kullanılmaz, az sayıdaki uzun düşünmeyi yok sayar ve toplamı
# düşük gösterirdi. Yeni bir modelin ya da ayarın değeri ölçülünce buraya eklenir.
_AVERAGE_THINKING: dict[tuple[str, ReasoningEffort], int] = {
    ("gpt-6-luna", "low"): 75,
    ("gpt-6.1-terra", "low"): 38,
    ("gpt-6.1-terra", "medium"): 236,
    ("gpt-6.2-sol", "low"): 3,
}


def average_thinking(gateway_model_name: str, effort: ReasoningEffort | None) -> int | None:
    """Modelin bu ayarda ortalama kaç token düşündüğü. Bilinmiyorsa None, tutar uydurulmaz."""
    if effort == "none":
        return 0
    if effort is None:
        # Sağlayıcının varsayılanı geçerlidir, modelin düşünüp düşünmediği bilinmez.
        return None
    # Aynı model geçitte "openai/" önekiyle de öneksiz de kayıtlı olabilir.
    return _AVERAGE_THINKING.get((gateway_model_name.rpartition("/")[2], effort))


class ExtraCost:
    """Tek bir cevabın ek tutarını ve notlarını denemeler bittikçe toplar."""

    def __init__(self) -> None:
        self.total = 0
        self._calls = 0
        self._notes: set[CostNote] = set()

    @property
    def notes(self) -> tuple[CostNote, ...]:
        return tuple(note for note in get_args(CostNote) if note in self._notes)

    def call_started(self) -> None:
        """Modele istek gidiyor. İkincisi, öncekinin başarısız olduğunu gösterir."""
        self._calls += 1
        if self._calls > 1:
            self._notes.add("failed_attempt")

    def if_lost(self) -> Self:
        """Servis şimdi çökse kalacak tutarı hesaplamak için kopya. Buradaki toplam değişmez."""
        lost = copy.copy(self)
        lost._notes = {*self._notes, "cost_unknown"}
        return lost

    def add_silent_failure(
        self, input_tokens: int, price: TokenPrice, thinking: int | None, max_output_tokens: int
    ) -> None:
        """Metin gelmeden biten ve ücretli olabilecek deneme. Girişi de ek tutara yazılır."""
        self._notes.add("no_usage_reported")
        self._add(input_tokens, input_tokens, price, thinking, max_output_tokens)

    def add_counted(
        self, usage: TokenUsage, price: TokenPrice, thinking: int | None, max_output_tokens: int
    ) -> None:
        """Token'ları metinden sayılan cevap. Giriş ve metin cost'tadır, düşünme eklenir."""
        self._notes.add("counted_text")
        left = max(max_output_tokens - usage.output_tokens, 0)
        self._add(0, usage.input_tokens, price, thinking, left)

    def add_search(
        self, hidden_tokens: int, unfinished: int, input_tokens: int, price: TokenPrice
    ) -> None:
        """Arama açıkken sayısı gelmeyen cevap.

        hidden_tokens sağlayıcının aramayla birlikte girişe eklediği, bizim görmediğimiz metindir.
        Biten aramanın ücreti cost'tadır. Bitmeyenin ücretinin alındığı kesin değildir.
        """
        if unfinished:
            self._notes.add("cost_unknown")
        price = price.for_input(input_tokens + hidden_tokens)
        fee = unfinished * (price.web_search_per_call or 0)
        self.total += fee + token_cost((hidden_tokens, price.input_per_mtok))

    def add_reported(self, usage: TokenUsage, effort: ReasoningEffort | None) -> None:
        """Sayılarını sağlayıcının gönderdiği cevap. Tahmin eklenmez, toplam gerçektir.

        Düşünmesi gereken model düşünmesini bildirmediyse toplamın onu içerdiği bilinmez.
        """
        if usage.reasoning_tokens is None and effort not in (None, "none"):
            self._notes.add("cost_unknown")

    def _add(
        self,
        billed_input: int,
        input_tokens: int,
        price: TokenPrice,
        thinking: int | None,
        room: int,
    ) -> None:
        """input_tokens yalnızca uzun giriş zammını seçer, tutara billed_input girer."""
        if thinking is None:
            self._notes.add("cost_unknown")
        hidden = min(thinking or 0, room)
        if hidden:
            self._notes.add("hidden_thinking")
        price = price.for_input(input_tokens)
        self.total += token_cost(
            (billed_input, price.input_per_mtok), (hidden, price.output_per_mtok)
        )
