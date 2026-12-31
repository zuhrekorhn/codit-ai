# 0010 — LiteLLM geçidi: kararları model servisine bırakan

Durum: Kabul edildi · Tarih: 2026-12-10 · Güncelleme: 2026-12-17 (tekrar deneme, devre kesici, harcama tavanı ve görsel istekleri, #312), 2026-12-22 (sağlayıcı anahtarları için veritabanı, #740), 2026-12-25 (sağlayıcı başına birden fazla anahtar, #903)

## Bağlam
Metin modellerine giden bütün istekler LiteLLM üzerinden geçiyor (ADR 0001). LiteLLM her sağlayıcının API'sini tek biçime (OpenAI biçimi) çeviriyor ve sağlayıcı anahtarlarını tutuyor. Hangi modelin seçileceğine ise `model` servisinin router'ı karar veriyor.

#35'te LiteLLM'i kurarken belgelerinde üç şey gördüm:

- LiteLLM'in harcama tavanı (`max_budget`) veritabanı olmadan çalışmıyor. Veritabanı yoksa ayar sessizce yok sayılıyor.
- Master key yönetici anahtarı ve bütçe kontrolünden muaf. Bütçeli anahtarlar (virtual key) da veritabanı istiyor.
- LiteLLM istek başına `max_tokens` sınırı koyamıyor.

Önce LiteLLM'e PostgreSQL'de ayrı bir veritabanı açmayı düşündüm. Sonra tavanın neye karşı koruduğuna baktım. Kodumuzdaki bir hatanın döngüye girmesine, LiteLLM anahtarının sızmasına ve ücretsiz denemenin kötüye kullanılmasına karşı koruyor. Bu üç riski de sağlayıcının kendi panelindeki aylık limit durduruyor. O limit bizim sistemimizin dışında olduğu için kodumuz bozulsa bile çalışıyor. LiteLLM'in bütçesi ise harcamayı istekten sonra sayıyor ve maliyeti kendi fiyat listesinden hesaplıyor. Bizim fiyat tablomuzla ikinci bir muhasebe olurdu. Veritabanı açılınca LiteLLM istek kayıtlarını da orada tutabiliyor, ayarına göre bu kayıtlar mesaj içeriğini şifresiz taşıyabiliyor. Bu da ADR 0009 ile çelişirdi.

## Karar

### LiteLLM'in veritabanında yalnızca sağlayıcı anahtarları durur
İlk karar LiteLLM'i veritabanısız çalıştırmaktı. 22 Aralık'ta değiştirdim, çünkü yöneticinin sağlayıcıyı ve anahtarını panelden ekleyebilmesini istiyorum (#740). Anahtarı bizim servislerimizden birinin veritabanına koymadım. O zaman anahtarın "yalnızca LiteLLM'de" durduğu kural bozulurdu.

- LiteLLM'in PostgreSQL'de kendi veritabanı ve kullanıcısı var. Bizim servislerimiz ona bağlanamıyor.
- Anahtarlar orada AES-256-GCM ile şifreli duruyor. Şifreleme anahtarı `.env`'deki `LITELLM_SALT_KEY` ve master key'den farklı. Boş bırakılırsa compose LiteLLM'i açmıyor. Boş değerle açılsaydı LiteLLM master key ile şifrelerdi ve bunu söylemezdi.
- Modeller ve ayarlar dosyadan okunmaya devam ediyor. Veritabanına bir model yazılsa bile LiteLLM onu yok sayıyor. Tek istisna fiyat listesinin yenilenme aralığı (`supported_db_objects: [model_cost_map]`, #337). LiteLLM listeyi altı saatte bir internetten yeniliyor, önceden yalnızca açılırken indiriyordu. Aralığı `litellm-keys` adımı kuruyor. Yeni liste bozuksa ya da çok küçülmüşse LiteLLM eskisini kullanmaya devam ediyor. LiteLLM kataloğun fiyatını değiştirmiyor. Listedeki yeni fiyatın kataloğa nasıl geçtiği ADR 0019'da.
- Harcama, hata ve istek kaydı kapalı. `scripts/litellm_database_check.py` bunu işaretli mesajlarla ve işaretli bir anahtarla deniyor. LiteLLM 1.114.2'de mesajın metni ne veritabanında ne log'da çıktı, anahtar da açık durmuyordu. Kapatamadığım tek kayıt, gün ve uç başına toplam istek sayısı. İçinde kullanıcı, model ya da metin yok.
- LiteLLM'in kendi yönetim ekranı kapalı.
- Sağlayıcılar sabit bir liste: OpenAI, Anthropic, Google ve DeepSeek. Panelden serbest adres girilmeyecek. Girilebilseydi bir adres değişikliği anahtarı başka bir sunucuya gönderebilirdi.
- Her sağlayıcının en çok üç anahtarı olacak. Ayrıntısı aşağıda, "Birden fazla anahtar" başlığında.

**Veritabanı kesilirse:** LiteLLM her model isteğinde yetkiye veritabanından bakıyor ve sonucu kısa süre aklında tutuyor. Bağlantıyı kesip denedim. En çok 20 saniye cevap verdi, sonra geçerli anahtarları da `401` ile reddetti, master key de buna dahildi. Bağlantı gelince kendiliğinden düzeldi. LiteLLM'in `allow_requests_on_db_unavailable` ayarı bunu önlüyor, ama kesinti boyunca geçersiz anahtarı da kabul ediyor, bu yüzden açmadım. Bugün bütün servislerin veritabanı aynı PostgreSQL'de. O durunca sohbet zaten duruyor, LiteLLM yeni bir kesinti nedeni eklemiyor. LiteLLM'in veritabanı ileride ayrı bir sunucuya taşınırsa bu yeniden düşünülmeli.

Bütçe, bütçeli anahtar ve harcama kaydı kullanılmaz. Master key `.env`'de durur. Onu yalnızca LiteLLM ve servislerin anahtarlarını kuran `litellm-keys` adımı bilir. OpenAI'ın görsel modellerine giden istekler de LiteLLM'den geçecek, çünkü OpenAI anahtarının tek yerde kalmasını istiyorum. Bu istekleri `media-jobs` gönderecek, fal.ai'ye ise doğrudan bağlanacak.

LiteLLM'e yalnızca iç ağdan erişilir. Yerelde portu yalnızca `127.0.0.1`'de açık. Canlıda gateway (Traefik) LiteLLM'e yol vermez. LiteLLM'in yönetim ekranı da bu yüzden dışarıdan açılamaz.

### Servislerin anahtarları
Veritabanı açılınca master key sağlayıcı anahtarlarını da değiştirebilir hale geldi. Bu yüzden onu servislerden aldım (#745).

- `model` ve `model-worker` `LITELLM_MODEL_KEY` ile bağlanıyor. Bu anahtar yalnızca metin ve görsel isteği gönderebiliyor, model listesini ve fiyat listesini okuyabiliyor.
- `media-jobs` `LITELLM_MEDIA_JOBS_KEY` ile bağlanıyor. Bu anahtar yalnızca görsel isteği gönderebiliyor.
- `model`'in API'si sağlayıcı anahtarlarını `LITELLM_PROVIDER_KEYS_KEY` ile yazıyor. Bu anahtar yalnızca dört sağlayıcının anahtar yuvalarına ulaşabiliyor, model çağıramıyor.
- İzinli uçların listesi `infra/litellm/keys.py`'de. compose'daki `litellm-keys` adımı onları her açılışta kuruyor. `.env`'de değeri değişen anahtarın eskisini siliyor.
- `model`'in anahtarının "yalnızca görüntüleyen yönetici" rolü var, çünkü fiyat listesinin tarihini veren uç bunu istiyor. Rol yeni bir uç açmıyor. Denedim, izinli listede olmayan bütün yönetim uçları `403` döndü.

### Sağlayıcı anahtarının girilmesi (#746)
- Anahtarı yalnızca admin girebiliyor. Kaydedilmeden önce sağlayıcının ücretsiz model listesi ucunda deneniyor. Sağlayıcı reddederse ya da ulaşılamazsa eski anahtar yerinde kalıyor.
- Adresler kodda sabit ve yönlendirme izlenmiyor. LiteLLM'in kendi deneme ucunu kullanmadım, çünkü o modele ücretli bir istek gönderiyor.
- Anahtar hiçbir cevapta, log'da ve denetim kaydında yer almıyor, son haneleri de yazılmıyor. Bir test bunu işaretli bir anahtarla dört ayrı durumda deniyor.
- Denetim kaydı değişiklikten önce yazılıyor. LiteLLM anahtarı değiştirip cevabı yolda kaybolursa değişikliğin kaydı yine kalıyor.
- Kaldırırken önce sağlayıcının modelleri kapanıyor, sonra anahtar siliniyor. Modellerden biri bir kuraldaysa hiçbir şey değişmiyor.

### Anahtarın modele bağlanması (#747)
- Dört sağlayıcının `infra/litellm/config.prod.yaml`'da her anahtar yuvası için bir satırı var. Satırda anahtarın kendisi değil, veritabanındaki adı yazıyor. Yeni bir model eklemek için dosyayı değiştirmek gerekmiyor.
- Sağlayıcının anahtarı hiçbir kaba ortam değişkeni olarak verilmiyor. Verilseydi LiteLLM kaydı bulamadığında onu kullanırdı ve panelden kaldırılan sağlayıcı çalışmaya devam ederdi.
- Her satırda resmi adres hem `api_base` hem `base_url` olarak yazıyor. Biri eksikken anahtarın kaydına başka bir adres ekledim ve dört sağlayıcının isteği de oraya gitti. İkisi yazınca hiçbiri gitmedi. `tests/infra/test_litellm_providers.py` bunu denetliyor.

### Birden fazla anahtar (#903)
Bir anahtar iptal olunca sağlayıcının bütün modelleri duruyordu. Bu yüzden aynı sağlayıcıya birden fazla anahtar girilebilmesine karar verdim.

- LiteLLM'de her sağlayıcının üç yuvası var. OpenAI'ınkiler `openai`, `openai-2` ve `openai-3`. Bugünkü anahtar ilk yuvada kalıyor. Dördüncü bir anahtar gerekirse `config.prod.yaml`'a ve `keys.py`'ye yuva ekleyeceğim.
- Geçici bir LiteLLM 1.114.2 kurup sahte anahtarlarla denedim. Yuvaya anahtar yazınca LiteLLM yeniden başlamadan onu kullandı. Boş ya da geçersiz bir yuva yalnızca kendi isteklerini reddetti, diğer yuvalar çalışmaya devam etti. Model listesi her anahtarın açtığı modelleri yuvanın adıyla ayrı ayrı verdi.
- Anahtarı `model` servisi seçecek. `chat` yalnızca sohbetin kimliğini gönderecek. `model` anahtarı bu kimlikten hesaplayacak, yani aynı sohbet hep aynı anahtara gidecek. OpenAI'ın önbelleği hesaplar arasında paylaşılmadığı için sohbetin anahtar değiştirmesini istemiyorum.
- Aynı anahtar iki yuvaya giremez, çünkü iptal olunca ikisi birden durur ve yedek sayılmaz. Anahtarı kaydederken SHA-256 özetini LiteLLM'deki kaydın bilgi alanına yazıyorum ve yeni anahtarı özetlerle karşılaştırıyorum. Özetten anahtara dönülemez. Özeti olmayan eski kaydı LiteLLM'in gösterdiği ilk ve son iki karakterden tanıyorum. Aynı hesabın iki farklı anahtarını ayırt edemiyorum.
- Sohbetin hangi anahtarda olduğunu bir yere kaydetmeyeceğim. Önbellek kısa ömürlü. Sohbet anahtar değiştirirse bedeli bir kez pahalı giriştir, cevap bozulmaz.
- Yönetici bir modeli yalnızca bir anahtarda kapatabiliyor (#904). OpenAI'ın belgesine göre istek sınırı modele göre ayrı, yalnızca bazı model aileleri ortak sınır kullanıyor. Bu yüzden Terra'yı bir anahtarda kapatmak oradaki görsel modeline çoğu zaman yer açmaz. Bu ayar daha çok hangi işin hangi hesaptan harcanacağını ayırmaya yarıyor.
- Hesaplama anahtarların anlık yükünü bilmiyor. Yük belirgin biçimde ayrışırsa seçimi Redis'te tutmayı yeniden düşüneceğim. Bunun için yalnızca `model` değişecek.
- Anahtar geçersizse istek sıradaki anahtarla gönderilecek. Anahtar sınırına takılınca başka hesaba geçmek ayrı bir ayar olacak ve kapalı başlayacak. OpenAI'ın sözleşmesi kullanım sınırlarından kaçmayı yasaklıyor. Farklı hesapları bu amaçla kullanmadan önce OpenAI'a yazılı soracağım.

Seçimi LiteLLM'e bırakmadım, çünkü yıldızlı kayıtta bozuk hesabı dinlendirmiyor (aşağıda, "Yük dengeleme"). Seçimi `chat`'in saklamasını da istemedim. Kısa ömürlü bir bilgi `chat`'in tablosuna ve sözleşmesine girerdi.

Anahtarların adı ve kimliği `model`'in `tbl_provider_keys` tablosunda duruyor. Hangi yuvanın dolu olduğunun asıl kaydı LiteLLM'de. Boş yuvaya yazarken LiteLLM'in var olan kaydı ezmeyen ucunu kullanıyorum, böylece aynı anda anahtar ekleyen iki yönetici birbirinin anahtarını silmiyor.

`chat` cevap isterken sohbetin kimliğini gönderiyor, `model` anahtarı bu kimlikten hesaplıyor. Aynı sohbet aynı anahtarda kaldığı için önbellek işe yarıyor. Bağ için kayıt tutmuyorum. Yük anahtarlara dengesiz dağılırsa aynı sözleşmeyle Redis'te tutulan bir bağa geçebilirim. Anahtar geçersizse ya da modeli açmıyorsa istek sıradaki anahtarla gidiyor. Hız sınırında geçmiyor, çünkü OpenAI'ın sözleşmesi sınırlardan kaçmayı yasaklıyor.

### Harcama tavanı
- Asıl tavanı sağlayıcının panelindeki aylık limit koyacaktı. O panele erişimim yok, elimde yalnızca API anahtarı var. Bu yüzden limiti ben ayarlayamıyorum ve ona güvenmiyorum.
- Harcama sınırı `billing`'de olacak. Kredisi olmayanın mesajı modele gitmeyecek, bunu kredi rezervi sağlayacak. `billing`'in kodunu henüz yazmadım. O güne kadar sistemimizde toplam bir harcama tavanı yok, bunu bilerek kabul ediyorum. Dışarıdan kullanıcı almadan önce bitmiş olması gerekiyor.
- Maliyetin esası bizim fiyat tablomuzdur (`services/model/SCHEMA.md`). LiteLLM'in hesapladığı maliyet kullanılmaz.

### Kararların sahibi `model` servisidir
- **Tekrar deneme:** LiteLLM'de kapalıdır (`num_retries: 0`). Tekrar denemenin tek sahibi `model` servisidir. İkisi birden tekrar deneseydi bir hata birkaç isteğe dönüşürdü. Akmaya başlamış bir cevabı LiteLLM sessizce tekrar denerse kullanıcıdan iki kez ücret alınabilirdi.
  - `model`, cevap başlamadan gelen geçici hatada aynı modeli bir kez daha dener. Geçici hata `429`, `504` dışındaki `5xx` ve hiç kurulamayan bağlantıdır. Denemeden önce 0,2 ile 0,5 saniye arasında rastgele bir süre bekler.
  - Model sustuysa ya da bağlantı sonradan koptuysa aynı modeli tekrar denemez, çünkü sağlayıcı ilk istek için ücret yazmış olabilir.
  - Kuralın tamamı `services/model/SCHEMA.md`'de, "Yedek modele geçiş" başlığındadır.
- **Yük dengeleme:** Panelden girilen anahtarlar arasında seçimi `model` yapacak (yukarıda, "Birden fazla anahtar"). `config.yaml`'da aynı adla iki hesabı olan bir modelde isteği hesaplara LiteLLM dağıtır ve hata veren hesabı 5 saniye dinlendirir. İkinci denemeyi `model` başlattığı için istek büyük olasılıkla sağlam hesaba gider.
  - Birden çok hesaba dağıtılacak model `config.yaml`'a kendi adıyla ve `allowed_fails: 0` ile yazılır. `openai/*` gibi yıldızlı bir kayda iki hesap bağlayınca LiteLLM v1.113.1 bozuk hesabı dinlendirmiyor. Bunu denediğimde tekrar denemeye rağmen 100 istekten 24 ile 31 arası cevapsız kaldı.
- **Devre kesici:** `model` servisinin LiteLLM'e açtığı devre, yalnızca LiteLLM'e ulaşılamayınca ve model susunca açılır. LiteLLM'in ilettiği `503` gibi bir cevap devreyi açmaz. Açsaydı tek bir hesabın hatası aynı modelin sağlam hesabını da kapatırdı.
- **Yedek model:** LiteLLM'de tanımlanmaz. Yedeğe geçmeye router karar verir. Metin akmaya başladıktan sonra yedeğe geçilmez (`docs/ARCHITECTURE.md`, "Kritik akışlar").
- **`max_tokens`:** `model` servisi her istekte `max_tokens` gönderir, değeri model kataloğundan alır. Katalogdaki sütunu `model` servisini yazarken ekleyeceğim.
- **Düşünme ayarı** (2026-12-18, #314): LiteLLM dosyasına yazılmaz. Değeri model kataloğunda durur ve `model` onu istekte gönderir. Önce Luna ve Terra'nın ayarı dosyadaydı. Dosyadaki ayar panelde ve kullanım kaydında görünmüyordu, panelden eklenen modeller de ayarsız kalıyordu.
  - `drop_params` kapalı kalır. Açılsaydı LiteLLM desteklenmeyen ayarı sessizce atardı ve hata gizlenirdi.
  - Tek istisna `store` alanı (2026-12-26, #939). `model` onu her istekte `false` gönderiyor ki OpenAI cevabı saklamasın. LiteLLM bu alanı Claude ve Gemini'de tanımıyor ve isteği reddediyor. Bu iki firmanın satırlarında yalnızca bu alanı çıkarıyorum (`additional_drop_params`).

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
İmaj sabit bir sürümle yazılır (`ghcr.io/berriai/litellm:1.114.2`). LiteLLM çok sık sürüm çıkarıyor. Sürümü bilerek, sürüm notlarını okuyarak yükselteceğim. Yükseltmeden önce `scripts/litellm_usage_check.py`, `scripts/litellm_claude_check.py`, `scripts/litellm_errors_check.py`, `scripts/litellm_image_check.py` ve `scripts/litellm_database_check.py` yeni sürümle çalıştırılır. `litellm_image_check.py` görsel isteğinin hiçbir hatada tekrar edilmediğini ve metnin log'a yazılmadığını dener.

### Görsel istekleri (21 Aralık güncellemesi, #354)
Görsel isteğini `media-jobs` gönderiyor, `model` değil. Metin yalnızca görseli üreten görevin belleğinde durmalı (ADR 0015) ve görsel 10–180 saniye sürüyor. `model`'den geçseydi metin ikinci bir servisin belleğine girerdi ve uzun çağrı kapanışı 40 saniye olan bir servise bağlanırdı.

- `media-jobs` LiteLLM'e yalnızca görsel ucuna ulaşabilen kendi anahtarıyla bağlanıyor (yukarıda, "Servislerin anahtarları"). İlk halinde master key kullanıyordu.
- Görselde tekrarın sahibi yok: hiçbir katman görsel isteğini tekrar etmez. `media-jobs` ortak istemciyi `retry=False` ile çağırıyor, LiteLLM `num_retries: 0` ile çalışıyor.
- LiteLLM 1.114.2'nin cevaplarını sahte sağlayıcıyla ölçtüm (`infra/README.md`, sahte görsel modelleri). Her hatada sağlayıcıya tek istek gitti. Red `400` ve `image_generation_user_error` türüyle, sağlayıcının hatası ve kopan bağlantı ikisi de `500` ve `internal_server_error` türüyle geliyor. Bu son ikisi ayırt edilemiyor.
- OpenAI desteklemediği boyutu da içerik reddiyle aynı türle döndürüyor. 25 Aralık'ta gerçek modele 512x512 isteyerek baktım. LiteLLM `code` alanına HTTP kodunu yazıyor, ama `param` alanını olduğu gibi iletiyor ve orada `size` yazıyor. `media-jobs` bu cevabı içerik reddi değil, `provider_error` sayıyor ve log'a `unsupported_size` yazıyor (#607).
- Devre kesici yalnızca LiteLLM'e ulaşılamayınca açılıyor (`transient_statuses=frozenset()`). LiteLLM'in ilettiği hata kodları devreyi açmıyor. Cevap vermeden asılı kalan bir LiteLLM devreyi hiç açmaz, her iş kendi süresini bekler.
- LiteLLM'in cevabından işin sonucuna giden tablo tek yerde: `contracts/events/README.md`, "Hata kodları". Örneğin `408` ve `504` `timeout`, istek gittikten sonra kopan bağlantı `interrupted` sayılır, ikisinde de sağlayıcının tahmini ücreti platform giderine yazılır.
- `model`'deki panelin "Dene" adapter'ı `500`'ü "ücretli olabilir" sayıyor, `media-jobs` ise `provider_error` ve 0 yazıyor. Fark bilinçli: "Dene" yalnızca panelde gösterilir, `billing`'e gitmez. İkisini sözleşme değişikliğiyle birlikte birleştireceğim.
- 6. adımda kullanıcının yüklediği görseller de `media-jobs`'tan geçecek.
- Birden fazla anahtar varsa görselin anahtarını `model` seçiyor, `media-jobs` yalnızca dönen model adını kullanıyor (#910). Anahtar reddedilirse o görsel hatayla kapanıyor ve tekrar edilmiyor. `media-jobs` reddi `model`'e bildiriyor, sonraki görsel sıradaki anahtarla gidiyor.

## Gerçek anahtarlar gelince yapılacaklar
- Her sağlayıcıda API verisinin model eğitiminde kullanılmadığını ve ne kadar saklandığını kontrol etmek (`docs/ARCHITECTURE.md`, hukuki kontrol listesindeki "sağlayıcı veri ayarları").
- Anahtarı panelden girmek (Sağlayıcılar, "Sağlayıcı ekle").
- Gemini'nin geçersiz anahtara ne cevap verdiğine LiteLLM üzerinden bakmak. 400 dönüyorsa sistem bunu anahtar hatası saymıyor ve sıradaki anahtara geçmiyor.
- Görsel modelini gerçek anahtarla bir kez denemek (tahmini 0,03 $). Bakılacaklar: katalogdaki fiyat OpenAI'ın fiyat listesiyle aynı mı; `output_tokens` katalogdaki `expected_output_tokens` ile aynı mı; `input_tokens` metnin bayt sayısı + 50'yi geçiyor mu; `usage` ayrıntılarında çıkışta metin token'ı var mı; reddedilen isteğin ücreti var mı (OpenAI'ın kullanım panelinden) ve redden sonra LiteLLM'in log'unda metin görünüyor mu; desteklenmeyen boyut (ör. `512x512`) hangi türle dönüyor.

## Sonuçlar
- Artı: Sağlayıcı anahtarı sunucuya girmeden değiştirilebilecek ve LiteLLM yeniden başlamayacak.
- Eksi: LiteLLM'in artık kendi durumu var. Sürüm yükseltince tablolarını da değiştiriyor, bu yüzden önce yedek almak gerekiyor. Belleği de yaklaşık 350 MB'tan 940 MB'a çıktı.
- Eksi: `LITELLM_SALT_KEY` kaybolursa kayıtlı anahtarlar okunamaz ve yeniden girilir. Kopyası parola yöneticisinde durmalı.
- Artı: Mesaj içeriği LiteLLM'de ne log'a ne veritabanına yazılıyor.
- Artı: Tekrar deneme, yedek model ve maliyet hesabının tek bir sahibi var.
- Artı: Bir servisin LiteLLM anahtarı sızarsa sağlayıcı anahtarları okunamaz ve değiştirilemez. `media-jobs`'un anahtarıyla sohbet modeli de çağrılamaz.
- Eksi: Sızan anahtarla o servisin kullandığı modeller yine çağrılabilir. `billing`'deki sınır bunu durdurmaz, çünkü o istekler `billing`'den geçmez. Bu riski, LiteLLM'in iç ağda durmasıyla sınırlıyorum.
- Eksi: LiteLLM ile sağlayıcı arasındaki bağlantı koparsa `model` bunu `500` olarak görüyor ve isteği tekrar deniyor. Sağlayıcı ilk istek için ücret yazdıysa bize iki kez maliyet çıkar. Kullanıcıdan ikinci kez ücret alınmaz.
- Eksi: LiteLLM tek bir kopya olarak çalışıyor ve bütün metin cevapları ondan geçiyor. Çökerse hiçbir model cevap veremez. `model` servisinin zaman aşımı ve devre kesicisi bu durumu yakalar. Canlıda iki kopya çalıştırmayı staging kurulurken değerlendireceğim.

## Ne zaman yeniden değerlendirilir
- İkinci bir sağlayıcı hesabı ya da LiteLLM'in ikinci kopyası geldiğinde. Dinlendirilen hesabın bilgisi kopyalar arasında kendiliğinden paylaşılmaz.
- LiteLLM'de bütçe gerektiğinde. Veritabanı ve servis başına anahtar artık var, bütçe onların üzerine kurulabilir.
- `media-jobs`, LiteLLM üzerinden görsel modellerini çağırmaya başladığında. Bunu 21 Aralık'ta değerlendirdim, sonuç yukarıdaki "Görsel istekleri" bölümünde.
