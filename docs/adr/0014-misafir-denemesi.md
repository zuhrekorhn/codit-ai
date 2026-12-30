# 0014 — Üye olmadan ücretsiz mesaj

Durum: Kabul edildi · Tarih: 2026-12-15

## Bağlam
Siteyi ilk kez açan kişi bugün giriş düğmesinden başka bir şey görmüyor. Ürünü denemeden üye olmasını istemek çoğu ziyaretçiyi kaçırır. Yönetim de ilk mesajın üye olmadan yazılabilmesini istiyor.

Her ücretsiz mesajın parasını biz ödüyoruz. Bu yüzden iki soruya cevap vermem gerekiyordu. Üye olmayan birini nasıl tanıyacağım? Bir botun bütün bütçeyi harcamasını nasıl önleyeceğim?

## Karar

### Tarayıcı başına günde 1 mesaj
Ziyaretçi her gün 1 ücretsiz mesaj yazabilir. Gün, İstanbul saatiyle gece yarısı değişir. Aynı gün ikinci mesajda kayıt penceresi açılır ve yazdığı mesaj kaybolmaz. Üye olmazsa ertesi gün aynı sohbete devam edebilir. Sayıyı yönetim belirledi ve ayardan değişiyor.

### Misafir token'ı çerezde durur
`account`, deneme oturumu için imzalı bir token verir. Token'ı arayüzün sunucusu `HttpOnly` bir çerezde tutar ve isteklere kendisi ekler. Sayfadaki JavaScript onu göremez. Üyenin token'larını da aynı yöntemle saklıyorum (ADR 0012).

### Parmak izi yerine rastgele kimlik
Arayüzün sunucusu tarayıcıya rastgele bir kimlik verir ve onu 7 günlük bir çerezde tutar. Tarayıcının özelliklerinden parmak izi çıkarmıyorum. Aynı model iki telefonun parmak izi aynı çıkabiliyor ve biri diğerinin hakkını harcıyor. Parmak izi ayrıca kişisel veri sayılabilir.

Çerezini silen kişi yeniden hak alır. Bunu kabul ediyorum, çünkü maliyeti aşağıdaki sınırlar tutuyor.

### Maliyeti beş sınır tutar
- Cloudflare Turnstile, oturum açan kişinin bot olmadığını denetler. Cevabı `account` sunucuda doğrular.
- Aynı IP'den günde en fazla 10 ücretsiz mesaj yazılabilir. Bu sayı ve aşağıdaki tavan panelden değişir (güncelleme 2026-12-29, #997).
- Bütün ziyaretçilerin günlük toplamının bir tavanı vardır.
- Misafirin mesajı en fazla 4.000 karakter, cevabı en fazla 1.000 token olur. Mesajın uzunluğunu 29 Aralık'tan beri panelden değiştirebiliyorum (#1043).
- Yönetici denemeyi tamamen kapatabilir. Yeni bir kurulumda deneme kapalı başlar. Bu ayar önce `GUEST_CHAT_ENABLED` ortam değişkenindeydi. Artık `account`'un veritabanında duruyor, site de oradan okuyor (güncelleme 2026-12-29, #997).

IP sınırının çalışması için servislerin gerçek IP'yi görmesi gerekir. Arayüzün sunucusu bunu Traefik'e iletir. Traefik yalnızca güvendiği adreslerden gelen bilgiyi kabul eder.

### Hata olursa hak yanmaz
Cevap bizim tarafımızdaki bir hatayla üretilemezse misafir aynı soruyu yeniden deneyebilir. Cihazının hakkı yeniden düşmez. Sınırsız denemesin diye bir soru en fazla 2 kez yeniden denenir.

Yeniden deneme bize yine para harcatır. Bu yüzden IP'nin ve bütün ziyaretçilerin günlük sayısına eklenir (güncelleme 2026-12-20, #489). Önceden eklenmiyordu ve günlük tavan üç katına kadar aşılabiliyordu.

Hakkı olayla geri vermeyi de düşündüm. O zaman misafir, olay işlenene kadar "hakkın bitti" görürdü ve `account`'un mesaj olaylarını dinlemesi gerekirdi.

### Sohbet hesaba nasıl geçer
Ziyaretçi ikinci mesajını yazıp üye olursa ya da giriş yaparsa sohbeti hesabına kendiliğinden bağlanır, sonra bekleyen mesajı gönderilir. Girişe kendisi geldiyse önce sorarım, çünkü ortak bir bilgisayarda o sohbet başkasının olabilir.

### Veriler 7 gün sonra silinir
Üye olmayan ziyaretçinin sohbeti ve deneme oturumu 7 gün sonra kalıcı olarak silinir. Hesaba bağlanan sohbet üyenin sohbeti olur. Misafir isterse sohbetini hemen temizleyebilir. Misafir mesajları eğitim verisine girmez, çünkü misafirden o izni almıyorum.

## Sonuçlar
- Artı: Ziyaretçi ürünü hemen deniyor ve üye olunca sohbetini kaybetmiyor.
- Artı: En kötü gündeki maliyet bellidir. Günlük tavan ile bir mesajın en yüksek maliyetinin çarpımını aşamaz.
- Eksi: Tavan dolarsa o gün gerçek ziyaretçiler de deneyemez. Doğrudan kayıt penceresini görürler.
- Eksi: Aynı ofisten çok kişi denerse IP sınırına takılabilir. Sınırı ayardan yükseltebilirim.
- Eksi: Deneme oturumlarının token'ı için `account`'ta bir imza anahtarı daha saklıyorum.

## Yeniden değerlendirme
- Günlük tavan sık sık dolarsa. Önce botlara bakarım, sonra tavanı yükseltirim.
- Misafirlerin çoğu üye olmadan her gün geri gelirse. O zaman günlük hak yerine tek seferlik hakkı yönetimle konuşurum.
- Kredi sistemi gelince. Yeni üyenin bekleyen mesajının hangi krediyle gideceğine yönetim karar verecek.
