"""Düşünme ortalaması: yarıda kalan cevabın görünmeyen düşünmesi bununla tahmin edilir.

Ortalama biten cevaplardan gelir. Ortanca kullanılmaz, az sayıdaki uzun düşünmeyi yok sayar ve
toplamı düşük gösterirdi. Kuralın tamamı services/model/README.md'de, "Platformun ödediği ek
tutar" bölümünde.
"""

from model_service.domain.selection import ReasoningEffort

# Ortalama en az bu kadar cevaptan hesaplanır. Azında tek bir uzun düşünme sonucu belirlerdi.
MIN_ANSWERS = 20
# Önce bu kadar günün cevaplarına bakılır, bugün dahil. Sağlayıcı modeli değiştirirse ortalama
# bu sürede yenisine uyar.
RECENT_DAYS = 30


def expected_thinking(effort: ReasoningEffort | None, average: int | None) -> int | None:
    """Sayısı gelmeyen cevapta sayılacak düşünme token'ı. Bilinmiyorsa None, tutar uydurulmaz."""
    return 0 if effort == "none" else average
