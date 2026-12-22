# 0019 — Sağlayıcı fiyatları kendiliğinden güncellenir

Durum: Kabul edildi · Tarih: 2026-12-22

## Bağlam
Maliyet, kullanıcının kredisi ve harcama freni katalogdaki model fiyatından hesaplanıyor. Sağlayıcı fiyatını değiştirince bunu benim fark edip panelden girmem gerekiyordu. Her gün elle bakmak mümkün değil. İlk planımda sistem yalnızca uyaracaktı, fiyatı yine ben girecektim. Bu kararı değiştirdim.

LiteLLM sağlayıcıların fiyatlarını herkese açık bir listede tutuyor ve listeyi altı saatte bir yeniliyor (#760). Listeyi insanlar hazırlıyor, yani yanlış bir fiyat da gelebilir. Fiyat yanlışlıkla yükselirse kullanıcının kredisi hızlı biter. Yanlışlıkla düşerse farkı ben öderim ve harcama freni de geç devreye girer.

## Karar
`model` servisi kayıtlı fiyatları düzenli olarak listeyle karşılaştırır.

1. Olağan bir değişiklik kendiliğinden kaydedilir. Eski fiyat geçmişte kalır.
2. Olağan dışı bir değişiklikte ikinci kaynağa, OpenRouter'ın herkese açık listesine bakılır. Orada da aynı tutar yazıyorsa fiyat kaydedilir.
3. İkinci kaynak doğrulamazsa eski fiyat geçerli kalır ve sonraki kontrollerde yeniden bakılır. 24 saat doğrulanmazsa yöneticiye sorulur.
4. Her değişiklik Dashboard'un üstünde sarı bir kutuda görünür. Yönetici "Gördüm" diyene kadar kalır, kimin ne zaman gördüğü kaydedilir. "Gördüm" fiyatı onaylamak anlamına gelmez.

### Olağan değişiklik
- Her ücret ayrı ölçülür. Eski ücretin en çok iki katı ve en az yarısı olan yeni ücret olağandır. Tam iki kat da olağandır.
- Ücretin sıfıra inmesi ya da sıfırdan çıkması olağan dışıdır.
- Aynı ölçü, bir insanın ya da ikinci kaynağın doğruladığı son fiyata göre de yapılır. Yoksa art arda gelen küçük artışlar sınıra hiç takılmazdı.
- Bir ücretin listeden kaybolması olağan dışıdır. Önbellek ücreti boş kalırsa o token'lar giriş ücretiyle hesaplanır, bu bazı modellerde 20 kat fazladır.
- Uzun girişin zam sınırının değişmesi ve yeni bir arama ücreti olağan dışıdır.

### Doğrulama
- Giriş, çıkış ve değişen ücretlerin hepsi ikinci kaynakta da birebir aynı olmalı. Pay bırakmıyorum, tutarlar tam sayı.
- Model ikinci kaynakta yoksa ya da kaynağa ulaşılamazsa fiyat doğrulanmamış sayılır.
- 22 Aralık'ta iki listeyi karşılaştırdım. OpenAI ve Anthropic modellerinde giriş ve çıkış ücretleri aynıydı. DeepSeek'te farklıydı, çünkü OpenRouter orada başka firmaların fiyatını da gösteriyor. DeepSeek'te bu yüzden daha sık soru çıkabilir.
- İki listenin de kaynağı sağlayıcının fiyat sayfası. Eşleşmeleri yazım hatasını yakalar, ikisi de aynı yanlışı yaparsa yakalamaz.

### Yöneticinin fiyatı korunur
- Sistem yalnızca daha önce listeyle aynı olduğunu gördüğü bir fiyatı değiştirir. Yönetici farklı bir fiyat girdiyse ona dokunmaz, farkı sorar.
- Yöneticinin reddettiği fiyat, liste değişene kadar bir daha sorulmaz.

### Kayıt
- Yeni fiyat kaydedildikten bir dakika sonra başlar, geriye dönük uygulanmaz. O sırada süren istek başladığı andaki fiyatla biter.
- Fiyat, değişikliğin kaydı ve denetim kaydı aynı transaction'da yazılır. Denetim kaydında değişikliği yapan "system" görünür (ADR 0008).
- Bir ayar kendiliğinden yazmayı kapatır. Karşılaştırma ve uyarı o zaman da sürer.

### OpenRouter'a bağlılık
- İsteği `model-worker` gönderir, yalnızca olağan dışı bir değişiklik varken. Anahtar gerekmez ve bize ait bir bilgi gönderilmez.
- OpenRouter kapanırsa sohbet etkilenmez, yalnızca olağan dışı değişiklikler bana sorulur.

## Sonuçlar
- Liste iki katına kadar yanlış yazılırsa fiyat sorulmadan kaydedilir. Bu riski kabul ettim. Kutuda gördüğüm yanlış fiyatı panelden düzeltebilirim, yenisi bir dakikada başlar.
- Yanlış fiyatla hesaplanmış mesajlar kendiliğinden düzelmez. Fazla düşen krediyi elle geri vermem gerekir.
- Sağlayıcının duyurduğu fiyat, listede günü gelince karşılaştırmaya girer (#763).

## Değerlendirdiğim diğer yollar
- **Yalnızca uyarmak:** Uyarıya bakılana kadar maliyet eski fiyatla hesaplanırdı.
- **Listeyi sormadan kaydetmek:** Tek bir yazım hatası kullanıcının kredisini on kat hızlı bitirebilirdi.
- **LiteLLM'in hesapladığı maliyeti kullanmak:** Fiyat geçmişi ve onay bizde olmazdı (ADR 0010).
