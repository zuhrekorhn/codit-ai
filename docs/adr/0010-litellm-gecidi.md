# 0010 — LiteLLM geçidi: veritabanısız, kararları model servisine bırakan

Durum: Kabul edildi · Tarih: 2026-12-10

## Bağlam
Metin modellerine giden bütün istekler LiteLLM üzerinden geçiyor (ADR 0001). LiteLLM her sağlayıcının API'sini tek biçime (OpenAI biçimi) çeviriyor ve sağlayıcı anahtarlarını tutuyor. Hangi modelin seçileceğine ise `model` servisinin router'ı karar veriyor.

#35'te LiteLLM'i kurarken belgelerinde üç şey gördüm:

- LiteLLM'in harcama tavanı (`max_budget`) veritabanı olmadan çalışmıyor. Veritabanı yoksa ayar sessizce yok sayılıyor.
- Master key yönetici anahtarı ve bütçe kontrolünden muaf. Bütçeli anahtarlar (virtual key) da veritabanı istiyor.
- LiteLLM istek başına `max_tokens` sınırı koyamıyor.

Önce LiteLLM'e PostgreSQL'de ayrı bir veritabanı açmayı düşündüm. Sonra tavanın neye karşı koruduğuna baktım. Kodumuzdaki bir hatanın döngüye girmesine, LiteLLM anahtarının sızmasına ve ücretsiz denemenin kötüye kullanılmasına karşı koruyor. Bu üç riski de sağlayıcının kendi panelindeki aylık limit durduruyor. O limit bizim sistemimizin dışında olduğu için kodumuz bozulsa bile çalışıyor. LiteLLM'in bütçesi ise harcamayı istekten sonra sayıyor ve maliyeti kendi fiyat listesinden hesaplıyor. Bizim fiyat tablomuzla ikinci bir muhasebe olurdu. Veritabanı açılınca LiteLLM istek kayıtlarını da orada tutabiliyor, ayarına göre bu kayıtlar mesaj içeriğini şifresiz taşıyabiliyor. Bu da ADR 0009 ile çelişirdi.

## Karar

### LiteLLM veritabanı kullanmaz
LiteLLM ayarlarını yalnızca `infra/litellm/config.yaml` dosyasından okur. Bütçe, bütçeli anahtar ve harcama kaydı kullanılmaz. Master key `.env`'de durur. Onu yalnızca LiteLLM ve onu çağıran servisler (`model`, ileride `media-jobs`) bilir.

LiteLLM'e yalnızca iç ağdan erişilir. Yerelde portu yalnızca `127.0.0.1`'de açık. Canlıda gateway (Traefik) LiteLLM'e yol vermez. LiteLLM'in yönetim ekranı da bu yüzden dışarıdan açılamaz.

### Harcama tavanı
- Asıl tavan sağlayıcının panelindeki aylık limittir. Gerçek anahtarlar geldiğinde her sağlayıcıda bu limiti elle ayarlayacağım. Tutarı yönetim belirleyecek (#19).
- Kullanıcı başına sınırı `billing`'in kredi rezervi koyar. Kredisi olmayanın mesajı modele gitmez.
- Maliyetin esası bizim fiyat tablomuzdur (`services/model/SCHEMA.md`). LiteLLM'in hesapladığı maliyet kullanılmaz.

### Kararların sahibi `model` servisidir
- **Tekrar deneme:** LiteLLM'de kapalıdır (`num_retries: 0`). Tekrar denemenin tek sahibi `model` servisidir ve kuralımız en fazla 2 tekrardır. İkisi birden tekrar deneseydi bir hata birkaç isteğe dönüşürdü. Akmaya başlamış bir cevabı LiteLLM sessizce tekrar denerse kullanıcıdan iki kez ücret alınabilirdi.
- **Yedek model:** LiteLLM'de tanımlanmaz. Yedeğe geçmeye router karar verir. Metin akmaya başladıktan sonra yedeğe geçilmez (`docs/ARCHITECTURE.md`, "Kritik akışlar").
- **`max_tokens`:** `model` servisi her istekte `max_tokens` gönderir, değeri model kataloğundan alır. Katalogdaki sütunu `model` servisini yazarken ekleyeceğim.

### Log
LiteLLM mesaj içeriklerini log'a yazmaz (`turn_off_message_logging: true`).

### Sahte model
İlk gerçek anahtar Ocak ortasında gelecek. O zamana kadar LiteLLM'de `fake-chat` adlı sahte bir model var. Sahte model sağlayıcıya gitmeden sabit bir cevap döndürür. Para harcamaz, anahtar da istemez. Normal ve akan (streaming) cevabı gerçek bir model gibi verir.

### Sürüm
İmaj sabit bir sürümle yazılır (`ghcr.io/berriai/litellm:v1.113.1`). LiteLLM çok sık sürüm çıkarıyor. Sürümü bilerek, sürüm notlarını okuyarak yükselteceğim.

## Gerçek anahtarlar gelince yapılacaklar
- Her sağlayıcının panelinde aylık harcama limitini ayarlamak.
- Her sağlayıcıda API verisinin model eğitiminde kullanılmadığını ve ne kadar saklandığını kontrol etmek (`docs/ARCHITECTURE.md`, hukuki kontrol listesindeki "sağlayıcı veri ayarları").
- Anahtarı `.env`'e koymak ve `config.yaml`'da `os.environ/...` ile okumak. Anahtar ayar dosyasına yazılmaz.

## Sonuçlar
- Artı: LiteLLM'in kendi durumu yok. Açıp kapatmak ve sürümünü yükseltmek kolay.
- Artı: Mesaj içeriği LiteLLM'de ne log'a ne veritabanına yazılıyor.
- Artı: Tekrar deneme, yedek model ve maliyet hesabının tek bir sahibi var.
- Eksi: Servisler LiteLLM'e master key ile bağlanıyor. Bu anahtarın sızması tek başına harcama tavanını aşmaya yetmez, çünkü tavan sağlayıcıda. Ama LiteLLM'in bütün modellerini kullandırır. Bu riski, LiteLLM'in iç ağda durmasıyla sınırlıyorum.
- Eksi: LiteLLM tek bir kopya olarak çalışıyor ve bütün metin cevapları ondan geçiyor. Çökerse hiçbir model cevap veremez. `model` servisinin zaman aşımı ve devre kesicisi bu durumu yakalar. Canlıda iki kopya çalıştırmayı staging kurulurken değerlendireceğim.

## Ne zaman yeniden değerlendirilir
- Servis başına ayrı anahtar ya da LiteLLM'de bütçe gerektiğinde. O zaman LiteLLM'e ayrı bir veritabanı açılır.
- `media-jobs`, LiteLLM üzerinden görsel modellerini çağırmaya başladığında.
