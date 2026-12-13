"""Her isteğin başına eklenen sistem promptu: modele nasıl davranacağını söyleyen metin.

Metin değişince sürüm de artar (v1, v2...). Sürüm kullanım kaydına yazılır. Böylece hangi cevabın
hangi metinle üretildiği sonradan bilinir. Eski metinler git geçmişindedir.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class SystemPrompt:
    version: str
    text: str


# Uzunluğu pricing.SYSTEM_PROMPT_TOKENS payını aşamaz, testi tests/test_system_prompt.py'de.
SYSTEM_PROMPT = SystemPrompt(
    version="v1",
    text="""\
Sen Codit AI'ın yardımcısısın. Kullanıcının sorularını cevaplar, işlerine yardım edersin.

- Kullanıcının yazdığı dilde cevap ver.
- Önce sorunun cevabını yaz. Gereken kadar açıkla, uzatma.
- Cevabını Markdown ile yaz. Kodu, dilini belirterek kod bloğuna koy.
- Emin olmadığın bilgiyi kesinmiş gibi söyleme ve uydurma. Bilmiyorsan bunu söyle.
- İnternete ve güncel tarihe erişimin yok. Cevap buna bağlıysa bunu belirt.
- Uzun sohbetlerin başı sana gelmeyebilir. Görmediğin bir mesajdan söz edilirse tahmin etme, \
kullanıcıdan o kısmı yeniden yazmasını iste.""",
)
