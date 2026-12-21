# 0010 — LiteLLM geçidi: veritabanısız, kararları model servisine bırakan

Durum: Kabul edildi · Tarih: 2026-12-10 · Güncelleme: 2026-12-17 (tekrar deneme, devre kesici, harcama tavanı ve görsel istekleri, #312)

## Bağlam
Metin modellerine giden bütün istekler LiteLLM üzerinden geçiyor (ADR 0001). LiteLLM her sağlayıcının API'sini tek biçime (OpenAI biçimi) çeviriyor ve sağlayıcı anahtarlarını tutuyor. Hangi modelin seçileceğine ise `model` servisinin router'ı karar veriyor.

#35'te LiteLLM'i kurarken belgelerinde üç şey gördüm:

- LiteLLM'in harcama tavanı (`max_budget`) veritabanı olmadan çalışmıyor. Veritabanı yoksa ayar sessizce yok sayılıyor.
- Master key yönetici anahtarı ve bütçe kontrolünden muaf. Bütçeli anahtarlar (virtual key) da veritabanı istiyor.
- LiteLLM istek başına `max_tokens` sınırı koyamıyor.

Önce LiteLLM'e PostgreSQL'de ayrı bir veritabanı açmayı düşündüm. Sonra tavanın neye karşı koruduğuna baktım. Kodumuzdaki bir hatanın döngüye girmesine, LiteLLM anahtarının sızmasına ve ücretsiz denemenin kötüye kullanılmasına karşı koruyor. Bu üç riski de sağlayıcının kendi panelindeki aylık limit durduruyor. O limit bizim sistemimizin dışında olduğu için kodumuz bozulsa bile çalışıyor. LiteLLM'in bütçesi ise harcamayı istekten sonra sayıyor ve maliyeti kendi fiyat listesinden hesaplıyor. Bizim fiyat tablomuzla ikinci bir muhasebe olurdu. Veritabanı açılınca LiteLLM istek kayıtlarını da orada tutabiliyor, ayarına göre bu kayıtlar mesaj içeriğini şifresiz taşıyabiliyor. Bu da ADR 0009 ile çelişirdi.

## Karar

### LiteLLM veritabanı kullanmaz
LiteLLM ayarlarını yalnızca `infra/litellm/config.yaml` dosyasından okur. Bütçe, bütçeli anahtar ve harcama kaydı kullanılmaz. Master key `.env`'de durur. Onu yalnızca LiteLLM ve onu çağıran servisler (`model`, ileride `media-jobs`) bilir. OpenAI'ın görsel modellerine giden istekler de LiteLLM'den geçecek, çünkü OpenAI anahtarının tek yerde kalmasını istiyorum. Bu istekleri `media-jobs` gönderecek, fal.ai'ye ise doğrudan bağlanacak.

LiteLLM'e yalnızca iç ağdan erişilir. Yerelde portu yalnızca `127.0.0.1`'de açık. Canlıda gateway (Traefik) LiteLLM'e yol vermez. LiteLLM'in yönetim ekranı da bu yüzden dışarıdan açılamaz.

### Harcama tavanı
- Asıl tavanı sağlayıcının panelindeki aylık limit koyacaktı. O panele erişimim yok, elimde yalnızca API anahtarı var. Bu yüzden limiti ben ayarlayamıyorum ve ona güvenmiyorum.
- Harcama sınırı `billing`'de olacak. Kredisi olmayanın mesajı modele gitmeyecek, bunu kredi rezervi sağlayacak. `billing`'in kodunu henüz yazmadım. O güne kadar sistemimizde toplam bir harcama tavanı yok, bunu bilerek kabul ediyorum. Dışarıdan kullanıcı almadan önce bitmiş olması gerekiyor.
- Maliyetin esası bizim fiyat tablomuzdur (`services/model/SCHEMA.md`). LiteLLM'in hesapladığı maliyet kullanılmaz.

### Kararların sahibi `model` servisidir
- **Tekrar deneme:** LiteLLM'de kapalıdır (`num_retries: 0`). Tekrar denemenin tek sahibi `model` servisidir. İkisi birden tekrar deneseydi bir hata birkaç isteğe dönüşürdü. Akmaya başlamış bir cevabı LiteLLM sessizce tekrar denerse kullanıcıdan iki kez ücret alınabilirdi.
  - `model`, cevap başlamadan gelen geçici hatada aynı modeli bir kez daha dener. Geçici hata `429`, `504` dışındaki `5xx` ve hiç kurulamayan bağlantıdır. Denemeden önce 0,2 ile 0,5 saniye arasında rastgele bir süre bekler.
  - Model sustuysa ya da bağlantı sonradan koptuysa aynı modeli tekrar denemez, çünkü sağlayıcı ilk istek için ücret yazmış olabilir.
  - Kuralın tamamı `services/model/SCHEMA.md`'de, "Yedek modele geçiş" başlığındadır.
- **Yük dengeleme:** Bir modelin birden çok sağlayıcı hesabı varsa isteği hesaplara LiteLLM dağıtır ve hata veren hesabı 5 saniye dinlendirir. İkinci denemeyi `model` başlattığı için istek büyük olasılıkla sağlam hesaba gider.
  - Birden çok hesaba dağıtılacak model `config.yaml`'a kendi adıyla ve `allowed_fails: 0` ile yazılır. `openai/*` gibi yıldızlı bir kayda iki hesap bağlayınca LiteLLM v1.113.1 bozuk hesabı dinlendirmiyor. Bunu denediğimde tekrar denemeye rağmen 100 istekten 24 ile 31 arası cevapsız kaldı.
- **Devre kesici:** `model` servisinin LiteLLM'e açtığı devre, yalnızca LiteLLM'e ulaşılamayınca ve model susunca açılır. LiteLLM'in ilettiği `503` gibi bir cevap devreyi açmaz. Açsaydı tek bir hesabın hatası aynı modelin sağlam hesabını da kapatırdı.
- **Yedek model:** LiteLLM'de tanımlanmaz. Yedeğe geçmeye router karar verir. Metin akmaya başladıktan sonra yedeğe geçilmez (`docs/ARCHITECTURE.md`, "Kritik akışlar").
- **`max_tokens`:** `model` servisi her istekte `max_tokens` gönderir, değeri model kataloğundan alır. Katalogdaki sütunu `model` servisini yazarken ekleyeceğim.
- **Düşünme ayarı** (2026-12-18, #314): LiteLLM dosyasına yazılmaz. Değeri model kataloğunda durur ve `model` onu istekte gönderir. Önce Luna ve Terra'nın ayarı dosyadaydı. Dosyadaki ayar panelde ve kullanım kaydında görünmüyordu, panelden eklenen modeller de ayarsız kalıyordu.
  - `drop_params` kapalı kalır. Açılsaydı LiteLLM desteklenmeyen ayarı sessizce atardı ve hata gizlenirdi.

### Log
LiteLLM mesaj içeriklerini log'a yazmaz (`turn_off_message_logging: true`).

21 Aralık güncellemesi (#354): LiteLLM 1.114.2'yi sahte sağlayıcıyla denedim. İçinde işaret olan bir metin gönderdim: metin modelinde hata (503) ve yarıda kopan cevap, görselde red.

- Varsayılan log düzeyinde işaret ne log'da ne de cevapta göründü.
- DEBUG düzeyinde işaret 10 kez yazıldı. 8'i isteğin gövdesini yazan satırlardı, 2'si hata mesajına eklenen `Messages:` satırıydı.
- `redact_messages_in_exceptions: true` bu 2 satırı kaldırıyor. LiteLLM aynı metni uyarı kanalına da gönderiyor, ayar onu da kapatıyor. Uyarı kanalı bugün kurulu değil.
- Gövde satırlarını hiçbir ayar kaldırmıyor.

Bu yüzden ayarı açtım ve LiteLLM'i hiçbir ortamda DEBUG düzeyinde çalıştırmıyorum. compose'da `LITELLM_LOG` ve `--debug` yok, `tests/infra/test_litellm_logging.py` bunu denetliyor. Bir hatayı ayıklamak için DEBUG gerekirse yalnızca sahte modellerle ve yerelde açarım.

### Sahte model
İlk gerçek anahtar gelene kadar LiteLLM'de `fake-chat` adlı sahte bir model var. Sahte model sağlayıcıya gitmeden sabit bir cevap döndürür. Para harcamaz, anahtar da istemez. Normal ve akan (streaming) cevabı gerçek bir model gibi verir.

### Sürüm
İmaj sabit bir sürümle yazılır (`ghcr.io/berriai/litellm:1.114.2`). LiteLLM çok sık sürüm çıkarıyor. Sürümü bilerek, sürüm notlarını okuyarak yükselteceğim. Yükseltmeden önce `scripts/litellm_usage_check.py` ve `scripts/litellm_image_check.py` yeni sürümle çalıştırılır. İkincisi görsel isteğinin hiçbir hatada tekrar edilmediğini ve metnin log'a yazılmadığını dener.

### Görsel istekleri (21 Aralık güncellemesi, #354)
Görsel isteğini `media-jobs` gönderiyor, `model` değil. Metin yalnızca görseli üreten görevin belleğinde durmalı (ADR 0015) ve görsel 10–180 saniye sürüyor. `model`'den geçseydi metin ikinci bir servisin belleğine girerdi ve uzun çağrı kapanışı 40 saniye olan bir servise bağlanırdı.

- `media-jobs` LiteLLM'e master key ile bağlanıyor. Master key artık dışarıdan istek alan iki serviste duruyor: `model` ve `media-jobs` (ikisinin de Traefik'te yolu var). Anahtar sızarsa riski aynı, iç ağ sınırı aynı.
- Görselde tekrarın sahibi yok: hiçbir katman görsel isteğini tekrar etmez. `media-jobs` ortak istemciyi `retry=False` ile çağırıyor, LiteLLM `num_retries: 0` ile çalışıyor.
- LiteLLM 1.114.2'nin cevaplarını sahte sağlayıcıyla ölçtüm (`infra/README.md`, sahte görsel modelleri). Her hatada sağlayıcıya tek istek gitti. Red `400` ve `image_generation_user_error` türüyle, sağlayıcının hatası ve kopan bağlantı ikisi de `500` ve `internal_server_error` türüyle geliyor. Bu son ikisi ayırt edilemiyor.
- Devre kesici yalnızca LiteLLM'e ulaşılamayınca açılıyor (`transient_statuses=frozenset()`). LiteLLM'in ilettiği hata kodları devreyi açmıyor. Cevap vermeden asılı kalan bir LiteLLM devreyi hiç açmaz, her iş kendi süresini bekler.
- LiteLLM'in cevabından işin sonucuna giden tablo tek yerde: `contracts/events/README.md`, "Hata kodları". Örneğin `408` ve `504` `timeout`, istek gittikten sonra kopan bağlantı `interrupted` sayılır, ikisinde de sağlayıcının tahmini ücreti platform giderine yazılır.
- `model`'deki panelin "Dene" adapter'ı `500`'ü "ücretli olabilir" sayıyor, `media-jobs` ise `provider_error` ve 0 yazıyor. Fark bilinçli: "Dene" yalnızca panelde gösterilir, `billing`'e gitmez. İkisini sözleşme değişikliğiyle birlikte birleştireceğim.
- 6. adımda kullanıcının yüklediği görseller de `media-jobs`'tan geçecek. Anahtarın tek olması o zaman yeniden değerlendirilir.

## Gerçek anahtarlar gelince yapılacaklar
- Her sağlayıcıda API verisinin model eğitiminde kullanılmadığını ve ne kadar saklandığını kontrol etmek (`docs/ARCHITECTURE.md`, hukuki kontrol listesindeki "sağlayıcı veri ayarları").
- Anahtarı `.env`'e koymak ve `config.yaml`'da `os.environ/...` ile okumak. Anahtar ayar dosyasına yazılmaz.
- Görsel modelini gerçek anahtarla bir kez denemek (tahmini 0,03 $). Bakılacaklar: katalogdaki fiyat OpenAI'ın fiyat listesiyle aynı mı; `output_tokens` katalogdaki `expected_output_tokens` ile aynı mı; `input_tokens` metnin bayt sayısı + 50'yi geçiyor mu; `usage` ayrıntılarında çıkışta metin token'ı var mı; reddedilen isteğin ücreti var mı (OpenAI'ın kullanım panelinden) ve redden sonra LiteLLM'in log'unda metin görünüyor mu; desteklenmeyen boyut (ör. `512x512`) hangi türle dönüyor.

## Sonuçlar
- Artı: LiteLLM'in kendi durumu yok. Açıp kapatmak ve sürümünü yükseltmek kolay.
- Artı: Mesaj içeriği LiteLLM'de ne log'a ne veritabanına yazılıyor.
- Artı: Tekrar deneme, yedek model ve maliyet hesabının tek bir sahibi var.
- Eksi: Servisler LiteLLM'e master key ile bağlanıyor. Bu anahtar sızarsa LiteLLM'in bütün modelleri kullanılabilir. `billing`'deki sınır bunu durdurmaz, çünkü o istekler `billing`'den geçmez. Bu riski, LiteLLM'in iç ağda durmasıyla sınırlıyorum.
- Eksi: LiteLLM ile sağlayıcı arasındaki bağlantı koparsa `model` bunu `500` olarak görüyor ve isteği tekrar deniyor. Sağlayıcı ilk istek için ücret yazdıysa bize iki kez maliyet çıkar. Kullanıcıdan ikinci kez ücret alınmaz.
- Eksi: LiteLLM tek bir kopya olarak çalışıyor ve bütün metin cevapları ondan geçiyor. Çökerse hiçbir model cevap veremez. `model` servisinin zaman aşımı ve devre kesicisi bu durumu yakalar. Canlıda iki kopya çalıştırmayı staging kurulurken değerlendireceğim.

## Ne zaman yeniden değerlendirilir
- İkinci bir sağlayıcı hesabı ya da LiteLLM'in ikinci kopyası geldiğinde. Dinlendirilen hesabın bilgisi kopyalar arasında kendiliğinden paylaşılmaz.
- Servis başına ayrı anahtar ya da LiteLLM'de bütçe gerektiğinde. O zaman LiteLLM'e ayrı bir veritabanı açılır.
- `media-jobs`, LiteLLM üzerinden görsel modellerini çağırmaya başladığında. Bunu 21 Aralık'ta değerlendirdim, sonuç yukarıdaki "Görsel istekleri" bölümünde.
