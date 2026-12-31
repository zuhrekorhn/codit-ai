# Mimari

Son güncelleme: 14 Aralık 2026. Bu dosya mimarinin özetidir (Mikroservis Mimari Planı v2).

Belge bitmiş ürünü anlatır. Faz 3'ün sonunda `account`, `chat`, `model`, `usage` ve kullanıcı arayüzü çalışıyordu. Faz 4'te admin panelini yazıyorum, model, fiyat, kural ve işlem geçmişi ekranları hazır. Kullanım ve maliyet ekranları henüz yok. `billing` ve `media-jobs` da henüz yok. Dosyalar için S3 uyumlu bir depo kullanılacak, yerelde SeaweedFS (ADR 0016). `billing` gelene kadar `chat` her rezerv isteğini kendi içinde onaylıyor.

## Genel bakış

```
Kullanıcı arayüzü (Next.js)     Admin paneli (Next.js)
              \                  /
               API gateway (Traefik) ── Keycloak (giriş, roller)
                        |
   ┌──────────────── İş servisleri (Python + FastAPI) ────────────────┐
   │  account     chat      model ───────────► LiteLLM ─► Claude, GPT, │
   │                                                     Gemini, DeepSeek
   │  billing     usage     media-jobs ──────► LiteLLM ─► OpenAI görsel│
   └──────────────────────────────────────────────────────────────────┘
                        |
   RabbitMQ (olaylar) · PostgreSQL (servis başına DB) · Redis · S3 deposu
```

## Servisler

| Servis | Sorumluluk | Sahip olduğu veri | Yayınladığı olaylar |
| --- | --- | --- | --- |
| `account` | Profil, çalışma alanları ve üyelikleri, KVKK onay kayıtları, ücretsiz deneme hakkı, anonim sohbetin kayıt sonrası hesaba bağlanması | profiller, çalışma alanları, üyelikler, onaylar, deneme oturumları | `user.registered`, `user.deleted` |
| `chat` | Sohbet ve mesajlar, kredi rezervi isteme, model servisine istek, streaming (SSE) | sohbetler, mesajlar (şifreli), beğeniler, şikâyetler, outbox | `message.completed`, `message.failed` |
| `model` | Model kataloğu ve fiyatları, router kuralları, metin modelleri için LiteLLM adaptörü, soru setlerini modellere sormak ve sonuçları | modeller, fiyatlar, yönlendirme kuralları, eval çalışmaları | `model.tried` |
| `billing` | Kredi defteri, rezerv ve kesinleştirme, günlük harcama freni, abonelik ve paketler, ödeme, e-Arşiv fatura | defter kayıtları, rezervler, abonelikler, ödemeler, faturalar | şimdilik yok |
| `usage` | Kullanım olaylarını toplar, maliyet ve analiz özetlerini üretir, admin raporları, sistemin anlık durumu (ADR 0023) | kullanım olayları, günlük özetler | yok, sadece dinler |
| `media-jobs` | Görsel işleri (bugün LiteLLM üzerinden OpenAI, fal.ai ve video sonra), dosyaların tek sahibi: üretilen ve yüklenen görseller, şifreli (ADR 0015, ADR 0021) | işler, dosya kayıtları ve her dosyanın şifreli anahtarı | `media.completed`, `media.failed` |

`workspace_id` kimliğini `account` üretir. Diğer servisler bu kimliği yalnızca numara olarak saklar. Giriş bilgileri (e-posta, parola, roller) Keycloak'ta durur; `account` e-postanın kopyasını tutmaz.

Görsel ve video sağlayıcılarını (fal.ai ya da LiteLLM üzerinden bir görsel modeli) `media-jobs` çağırır. `model` servisi bu işlerde yalnızca katalog ve fiyat bilgisini verir. Yeni bir sağlayıcı, `media-jobs`'a yeni bir adapter olarak eklenir.

Admin paneli ayrı bir servis değildir. Gateway üzerinden servislerin admin yetkisi isteyen uçlarını çağırır. Kullanıcı arayüzünden ayrı bir uygulamadır ve kendi adresinde açılır. Keycloak'ta da kendi istemcisi vardır, admin rolü arayüzlerden yalnızca onun token'ında yazar. Yönetici paroladan sonra telefon kodunu da girer, servisler kodun girildiğini token'dan denetler (ADR 0012). İki arayüzün ortak sunucu kodu `packages/bff`'te, ortak düğmeleri `packages/ui`'de, cevabı biçimli gösteren kod `packages/markdown`'dadır.

## İletişim

Kullanıcı bir cevabı bekliyorsa senkron HTTP, beklemiyorsa RabbitMQ olayı.

| Çağrı | Yöntem |
| --- | --- |
| Tarayıcı → gateway → servisler | HTTPS + JWT |
| chat → model (tahmini maliyet ve seçim, sonra cevap) | HTTP; cevap SSE ile streaming |
| chat → billing (rezerv; tutar USD mikro-cent, krediye `billing` çevirir) | HTTP, senkron |
| chat → account (ücretsiz deneme hakkını düşme; deneme oturumunun kime bağlandığı; misafir token'ının açık anahtarları) | HTTP, senkron |
| account → Keycloak (kullanıcının kimliklerini ve onaylarını yazma, silinen hesabı kapatma ve silme, engellenen üyenin girişini kapatma ve açma) | HTTP, senkron. Hesap silerken ya da engellerken Keycloak cevap vermezse `account-worker` yeniden dener |
| media-jobs → billing (rezerv ve plan kontrolü, tutarın kredi karşılığı) | HTTP, senkron |
| media-jobs → model (katalog ve birim fiyat) | HTTP, senkron |
| usage → bütün servisler, RabbitMQ, LiteLLM ve Keycloak (yalnızca durumları, panelin Sistem sağlığı sayfası için) | HTTP, senkron. Tekrar denenmez, cevap saklanmaz (ADR 0023) |
| model → LiteLLM | HTTP (OpenAI formatı). Web araması açık cevap `/v1/responses`, kapalı olan `/v1/chat/completions` ucundan geçer (ADR 0017) |
| `message.completed`, `message.failed` → billing, usage | Olay |
| `model.tried` (yöneticinin denemesi, görsel isteği kontrolü ve sohbet özeti) → usage, billing | Olay |
| `user.registered` → chat (anonim sohbet hesaba bağlanır) | Olay |
| chat → media-jobs (görsel isteği: önce yer ayırma, mesajlar yazılınca metinle başlatma) | HTTP, senkron (sonuç olayla gelir) |
| chat → media-jobs (eklenen görselin sahibini kontrol etme ve modele vermek için okuma) | HTTP, senkron |
| `conversation.files_attached` (eklenen görseli sohbete bağlar) → media-jobs | Olay |
| `media.completed`, `media.failed` → chat, billing, usage | Olay |
| `user.deleted` → chat, billing, usage, media-jobs | Olay |
| media-jobs → LiteLLM (görsel) | HTTP, tek istek, tekrar denenmez. fal.ai gelince iş kuyruğu ve durum sorgusu |

Kurallar: veritabanı paylaşılmaz · outbox deseni · idempotent tüketici · sözleşme önce gelir (`contracts/`) · timeout + 2 retry + circuit breaker · her istekte `trace_id`.

## Kritik akışlar

### Mesaj gönderme

1. Tarayıcı mesajı `chat` servisine gönderir. `chat` önce `model`'e mesajın görsel isteyip istemediğini sorar. İstiyorsa mesaj aşağıdaki görsel akışına geçer (ADR 0018).
2. `chat`, `model` servisinden tahmin ister. Router modeli seçer (kural tablosu ya da kullanıcı seçimi), `model` de en kötü durumdaki maliyeti hesaplar.
3. `chat`, `billing`'den bu tutar kadar kredi rezervi ister. Kredi yetmezse `chat` cevabı kalan krediye göre kısaltıp bir kez daha ister. O da yetmezse cevap istenmez, kullanıcı ne yapabileceğini söyleyen bir uyarı görür. `billing` aynı istekte günlük harcama frenine de bakar.
4. Cevap LiteLLM → model → chat → tarayıcı yoluyla akarak gelir. Sağlayıcı ilk metin parçasından önce geçici bir hata verirse `model` aynı modeli bir kez daha dener, yine olmazsa router yedek modele geçer; hepsi başarısız olursa rezerv iptal edilir. Metin akmaya başladıktan sonraki hata yedeğe geçmez, mesaj hata olarak biter. Kullanıcının bağlantısı koparsa cevap arkada tamamlanır ve kaydedilir (ADR 0011).
5. `chat`, outbox üzerinden `message.completed` olayını yayınlar.
6. `billing` gerçek maliyeti düşer ve farkı iade eder; `usage` kullanımı kaydeder.

Rezerv kilidi belli bir süre sonra kendiliğinden düşer.

Mesaja görsel eklenirse tarayıcı görseli önce `media-jobs`'a yükler ve mesajla yalnızca dosyanın kimliğini gönderir. `chat` kimliği `media-jobs`'a kontrol ettirir, cevap istenirken görseli oradan okuyup `model`'e verir. Görsel eklenen mesaj görsel isteği sayılmaz (ADR 0021).

### Görsel oluşturma

1. Kullanıcı "Görsel oluştur" modunda metni yazar, oranı ve kaliteyi seçer. Arayüz yaklaşık krediyi önceden gösterir. Görseli düz mesajla da isteyebilir, o zaman tarifi `model` yazar ve tutar görselin altında görünür.
2. `chat`, `media-jobs`'tan yer ayırmasını ister. `media-jobs` fiyatı `model`'den alır ve `billing`'den en kötü duruma göre rezerv ister. Metin bu adımda gitmez.
3. `chat` kullanıcı mesajını ve bekleyen cevabı yazar, sonra metni `media-jobs`'a gönderir. `media-jobs` görseli LiteLLM üzerinden üretir, şifreler ve depoya yazar.
4. `media.completed` ile `chat` görseli mesaja bağlar, `billing` krediyi kesinleştirir, `usage` kaydeder. Hata olursa `media.failed` ile kullanıcıdan kredi düşmez.
5. Tarayıcı görseli kendi sitemizin adresinden ister. `media-jobs` sahibine bakar ve şifresini çözüp gönderir.

Ayrıntılar ADR 0015'te. Görsel beklerken sohbette yeni mesaj yazılamaz ve başlamış görsel durdurulamaz (ADR 0011).

### Ücretsiz ilk mesaj

Üye olmayan ziyaretçi günde 1 ücretsiz mesaj yazabilir (ADR 0014).

1. Tarayıcı Cloudflare Turnstile kontrolünü yapar. Arayüzün sunucusu `account`'tan deneme oturumu açtırır ve aldığı imzalı misafir token'ını `HttpOnly` bir çerezde tutar.
2. Arayüzün sunucusu mesajı misafir token'ıyla `chat`'e gönderir. `chat`, `account`'a sorar. `account` cihazın ve IP'nin o günkü mesajlarına ve günlük tavana bakıp hakkı düşer.
3. Mesaj misafir için seçilen modele gider, kredi yerine deneme hakkı düşülür. `chat` hakkı düşmeden önce `billing`'in günlük freninde yer ayırır.
4. Aynı gün ikinci mesajda kayıt/giriş ekranı açılır, yazılan mesaj taslak olarak bekler.
5. Kullanıcı Keycloak'ta kayıt olup ilk kez girince `account` profili ve kişisel çalışma alanını açar. Arayüz anonim sohbeti `chat`'in sahiplenme ucuyla hemen yeni hesaba bağlar, sonra taslağı gönderir. `user.registered` olayı da sohbeti bağlar, ama bu yalnızca yedek yoldur.

### Model ekleme ve pasifleştirme

1. Admin modelin adını yazar. Panel sağlayıcıyı, türü, yetenekleri ve fiyatı LiteLLM'in listesinden doldurur, admin fiyatı resmi sayfayla karşılaştırıp kaydeder.
2. Model "test" durumunda başlar, Türkçe eval seti çalışır.
3. Admin modeli aktif yapar. (`model.*` olayları planlanmıştır; dinleyeni çıkınca yayınlanır.)
4. Fiyat değişikliği yeni fiyat kaydı olarak eklenir. `model-worker` fiyatları saatte bir sağlayıcıların listesiyle karşılaştırır. Olağan değişikliği kendisi kaydeder, emin olamadığını admin'e sorar (ADR 0019).
5. Silme = pasifleştirme. Router kuralında kullanılan model pasifleştirilmeden önce yerine yedek seçilir.

## Altyapı

| Bileşen | Seçim |
| --- | --- |
| API gateway | Traefik |
| Kimlik | Keycloak. Token'lar tarayıcıda değil, arayüzün sunucusunun yazdığı şifreli çerezde durur (ADR 0012) |
| Model geçidi | LiteLLM Proxy |
| Veritabanı | PostgreSQL, servis başına ayrı veritabanı |
| Önbellek, hız sınırı | Redis |
| Kuyruk | RabbitMQ |
| Dosya depolama | S3 uyumlu depo. Yerelde SeaweedFS, canlıdaki seçim Faz 5'te. Depo yalnızca şifreli bayt görür (ADR 0015, ADR 0016) |
| İzleme | OpenTelemetry + Grafana, Prometheus, Loki, Tempo |
| Kod düzeni | Monorepo; Python tarafı tek uv workspace, tek `uv.lock` (ADR 0007). Arayüz tarafı tek npm workspace (`apps/`, `packages/`), tek `package-lock.json` |
| CI/CD | GitHub Actions, imaj taraması için Grype |
| Çalıştırma | Docker Compose; Kubernetes ancak gerekince |

Ortamlar: geliştirme (yerel `docker compose up`), staging, canlı.

## Güvenlik ve KVKK

- Kimlik: Keycloak token'ı (JWT) her istekte gelir, servisler imzayı kendileri doğrular. `account` ilk girişte kullanıcının bizdeki kimliğini (`uid`) ve çalışma alanlarını (`wids`) Keycloak'a yazar, bunlar token'la taşınır; servisler kimlik için `account`'a sormaz. Verilen zorunlu onaylar da aynı yolla (`consents`) taşınır, cevap üreten uçlar onları token'dan denetler (ADR 0013). Çalışma alanı adreste yer alır ve token'daki listeyle karşılaştırılır. Bilinen sınır: liste token yenilenene kadar eski kalabilir; kurumsal sürümden önce yeniden değerlendirilecek. Ayrıntı: `contracts/openapi/README.md`.
- Canlıda dışarıya yalnızca site, panel ve Keycloak'ın giriş sayfaları açık, hepsi HTTPS ile. Servislerin adresleri Traefik'in iç girişinde durur ve onları yalnızca site ile panelin sunucusu çağırır. Keycloak'ın yönetim ekranı ve `master` realm'i dışarıya kapalı (`infra/README.md`, "Dış erişim ve HTTPS").
- Sağlayıcı key'leri yalnızca LiteLLM'de. LiteLLM'e yalnızca iç ağdan erişilir. Kendi veritabanında yalnızca bu anahtarları şifreli tutar. İstek kaydı yazmaz, tekrar denemez ve yedek modele geçmez. Bu kararlar `model` servisinin router'ındadır. Harcama sınırı `billing`'in kredi rezervinde ve günlük freninde olacak, o yazılana kadar toplam bir tavan yok (ADR 0010).
- Mesaj içerikleri şifreli, ayrı tabloda. Admin panelde "analiz görüntüle" ve "sohbet içeriği görüntüle" ayrı yetkiler; içerik görüntüleme loglanır.
- Her servis RabbitMQ'ya kendi kullanıcısıyla bağlanır. Yalnızca kendi kuyruğunu okuyabilir ve kendi olaylarını gönderebilir. Dinleyen servis olayı gönderenin adını da denetler (ADR 0003).
- Şifreleme zarf şifrelemedir. Veri anahtarları `chat` veritabanında ana anahtarla şifrelenmiş durur. Ana anahtar bugün `chat`'in `.env` dosyasında durur, canlı ortamın sunucusu seçilince bir anahtar kasasına (KMS) taşınır (ADR 0009).
- Sırlar her ortamda ayrıdır: geliştirmede `.env`, CI'da GitHub Secrets, staging ve canlıda sunucudaki `.env`. Asıl kopyalar bir parola yöneticisinde durur. Canlıdaki gerçek veriler staging'e kopyalanmaz (ADR 0009).
- Mesajlar ileride model eğitiminde kullanılabilir. Yalnızca `product_improvement` izni açık olan üyelerin mesajları, kişisel bilgileri temizlenerek alınır. Ücretsiz deneme mesajları alınmaz (ADR 0009).
- Admin işlemleri değiştirilemez bir denetim kaydına yazılır. Her servis kendi işlemlerinin kaydını kendi veritabanında, değişiklikle aynı transaction'da tutar (ADR 0008).
- Zorunlu onaylar token'da taşınır, cevap üreten servis kendisi denetler. Onay vermeyen kullanıcı verisini görebilir ve hesabını silebilir (ADR 0013).
- Saklama süreleri ve hesap silme [DATA_RETENTION.md](DATA_RETENTION.md) belgesinde. Süreler danışman teyidine kadar geçicidir.
- İki arayüz de her sayfayı Content-Security-Policy başlığıyla gönderir. Yalnızca o isteğin nonce'unu taşıyan betik çalışır ve sayfa başka bir sitenin içine alınamaz. Dışarıdan betik ya da görsel getiren her özellik (ör. Turnstile) bu kurallara kendi adresini ekler. Ayrıntı: `apps/web/README.md`.
- Ücretsiz deneme için Turnstile + IP/cihaz limiti.
- Hız sınırı iki katmandır: gateway IP adresine göre sınırlar (bot ve aşırı istek dalgası), servis kullanıcıya göre sınırlar (`libs/platform` + Redis, token doğrulandıktan sonra). Gateway JWT doğrulamaz; ayrıntı ve gerekçe ADR 0004 güncellemesinde.
- Hukuki kontrol listesi (avukat/KVKK danışmanı ile doğrulanacak): aydınlatma metni, ürün geliştirme için açık rıza, yurt dışına aktarım, saklama ve imha, silme/indirme talepleri, sağlayıcı veri ayarları, kullanıcı ve mesafeli satış sözleşmeleri, mesajların model eğitiminde kullanılması (rıza metni, iznin geri alınması, sağlayıcıların çıktı kullanım şartları; ADR 0009).

## Ürün kararları

- Önce bireysel kullanıcı. Veri modeli ilk günden `workspace` mantığında; kurumsal müşteride aynı çalışma alanına birden fazla üye eklenir.
- Planlar: deneme (1 mesaj) · Temel (aylık) · Pro (aylık, daha fazla kredi + görsel/video) · ek kredi paketi · kurumsal (sonra, kullanıcı başı + ortak havuz).
- Abonelik kredisi ay sonunda sıfırlanır, ek paket kredisi devreder. Defterde her kredinin kaynağı ve son kullanma tarihi tutulur; önce süresi en erken dolan kredi harcanır. Hoş geldin kredisi ayrı tutulur, ücretli kredi yetmediğinde kullanılır.
- Ödeme: Codit'in e-ticaret sitelerinde kullandığı mevcut sanal POS sağlayıcısı (tekrarlayan ödeme desteği teyit edilecek).
