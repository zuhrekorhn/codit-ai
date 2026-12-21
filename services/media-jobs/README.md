# media-jobs servisi

Durum: veritabanı tasarımı [SCHEMA.md](SCHEMA.md) dosyasında, HTTP sözleşmesi `contracts/openapi/media-jobs.yaml` dosyasında. Servis sahte bir görsel sağlayıcısıyla çalışıyor (#353): iş açılıyor, krediden yer ayrılıyor, görsel üretilip şifreli olarak depoya yazılıyor ve kullanıcı onu kendi sitemizden indirebiliyor. Gerçek sağlayıcı #354'te, kredinin düşmesi ve sohbete bağlanması #355'te, silme #356'da, arayüz ve yaklaşık kredi ucu (`estimateMedia`) #357'de gelecek.

## Sorumluluk
Görsel ve video işleri, sağlayıcı adaptörleri, durum takibi, dosyaların kaydı ve şifrelenmesi (S3 uyumlu depo, ADR 0015, ADR 0016).

## Sahip olduğu veri
işler, dosya kayıtları (dosyaların kendisi depoda, şifreli). İstek metni burada saklanmaz. Ayrıntılar: [SCHEMA.md](SCHEMA.md)

## Yayınladığı olaylar
media.completed, media.failed

## Dinlediği olaylar
user.deleted (#356'dan sonra)

## Uçlar

| Uç | Kim çağırır | Ne yapar |
| --- | --- | --- |
| `POST /internal/jobs` | `chat` | Krediden yer ayırır, işi açar. Kredi yetmezse 402, sınır dolduysa 429. |
| `POST /internal/jobs/start` | `chat` | İstek metnini alır, görseli üretmeye başlar (202). |
| `POST /internal/jobs/cancel` | `chat` | Başlamamış işi kapatır, ayrılan yeri geri verir. |
| `GET /internal/jobs/by-message/{message_id}` | `chat` | İşin son halini döner. |
| `GET /v1/workspaces/{ws}/files/{id}/content` | tarayıcı (gateway'den) | Görseli şifresi çözülmüş olarak döner. Başka çalışma alanına 404. |

İç uçlar Traefik'ten dışarı açılmaz, yalnızca `chat`'in servis token'ını kabul eder. Dosya ucunun cevabında kayıtlı tür, `nosniff`, CSP `sandbox` ve `Cache-Control: private` vardır.

Görseli isteği alan API süreci üretir, çünkü metin yalnızca o görevin belleğinde durur. `media-jobs-worker` görsel üretmez. Olayları gönderir, yarıda kalan işleri süpürür ve eski kayıtları siler.

## Ayarlar

Hepsi `compose.yaml`'da. Değiştirmek istediklerim `.env`'de:

| Ayar | Varsayılan | Anlamı |
| --- | --- | --- |
| `MEDIA_JOBS_IMAGE_PROVIDER` | yok | Bugün yalnızca `fake`. Varsayılanı yok, canlıda sahte sağlayıcı yanlışlıkla açılmasın diye. Compose'da yazılı, `.env`'de yalnızca servisi Docker dışında açarken gerekir. |
| `MEDIA_JOBS_FAKE_IMAGE_BEHAVIOR` | `ok` | Sahte sağlayıcının davranışı, aşağıda. |
| `MEDIA_JOBS_MAX_RUNNING` | 10 | Bir süreçte aynı anda üretilen görsel. Fazlası 503 alır. |
| `MEDIA_JOBS_MAX_OPEN_JOBS` | 50 | Bütün kopyalarda açık iş. Fazlası 503 alır. |
| `MEDIA_JOBS_MAX_DOWNLOADS` | 12 | Bir süreçte aynı anda indirilen dosya. |

Sahte sağlayıcının davranışları (`adapters/fake_images.py`):

| Davranış | Sonuç |
| --- | --- |
| `ok` | Tek renkli bir PNG ve token sayıları gelir. İş `completed`. |
| `no_usage` | Görsel gelir, token sayısı gelmez. Tutar tahminle hesaplanır. |
| `reject` | Sağlayıcı isteği reddeder. İş `failed` (`rejected`). |
| `error` | Sağlayıcı hata verir. İş `failed` (`provider_error`). |
| `slow` | 200 saniye bekler, sağlayıcıya ayrılan süre 180 saniye. İş `failed` (`timeout`). |
| `hang` | Süreç öldürülene kadar bekler. Çökme denemesi içindir. |

Davranışı değiştirip yalnızca API'yi yeniden açmak yeter:

```
MEDIA_JOBS_FAKE_IMAGE_BEHAVIOR=error docker compose --profile apps up -d --wait media-jobs
```

## Uçtan uca deneme

Bütün profiller açıkken repo kökünden:

```
uv run python scripts/media_jobs_check.py
```

Betik `chat`'in yerine bir iş açar ve başlatır, test kullanıcısıyla görseli indirir ve başka çalışma alanından aynı dosyanın 404 aldığına bakar. Para harcanmaz. Kredi yetmezse 402 alır ve ne yapılacağını yazar.

İki durum elle denenir:

- **Çökme.** Davranışı `hang` yapıp betiği çalıştırırım. Betik 30 saniye bekleyip "iş bitmedi" der. O sırada `docker compose kill media-jobs` ile süreci öldürürüm. İş başladıktan 6 dakika sonra `media-jobs-worker` onu `failed` (`interrupted`) yapar ve depoya yazılmış olabilecek nesneyi siler.
- **Süre.** Davranışı `slow` yaparım. İş yaklaşık 3 dakika sonra `failed` (`timeout`) olur.

İşin durumunu `media_jobs` veritabanından okurum:

```sql
SELECT status, error_code, started_at, finished_at FROM tbl_media_jobs ORDER BY created_at DESC LIMIT 5;
```

Ölçümler ve panodaki kartlar `infra/README.md`'de, "Görsel işleri" bölümünde.

## Bellek

Bir API süreci en kötü durumda yaklaşık 1,1 GiB bellek tutar. Şifre çözülürken şifreli ve açık bayt birlikte durur, yani 12 indirmenin her biri en çok 40 MiB tutar. 10 görsel kaydının her biri de ham, şifreli ve (#354'te) base64 bayt için en çok 60 MiB tutar. Gerçek görseller 1-3 MiB olduğu için bugün birkaç on MiB kullanır. Kopyaların belleğini staging'de bu sayıya göre ayarlayacağım.

## Ara dönem (#355'e kadar)

Görsel üretiliyor ama parası henüz düşmüyor. Bu bilerek böyle, #355'te düzelecek:

- Kullanıcının kredisinden yer ayrılır ama düşülmez. Rezervin süresi dolunca yer geri gelir. Kullanım kaydı da yazılmaz.
- `media.completed` ve `media.failed` olaylarını `billing`, `usage` ve `chat` henüz tanımıyor. Olaylar üçünün de ölü mektup kuyruğuna (`*.events.dlq`) gider, log'da `consumer.no_handler` hatası görünür.
- `billing`'in defter kontrolü bu işler için `missing_result` yazar (`source=media`). Ayrılan yerler süreleri dolana kadar günlük frende sayılır. Çok görsel denersem ücretsiz fren erken dolabilir.
- Ölü mektup kuyruklarındaki olayları silmem. #355'te onları kuyruklarına geri taşıyacağım, o zaman kredi düşer ve kayıt yazılır. `docker compose down -v` bu kuyrukları da siler. Olay kaybolursa `tbl_outbox`'tan yeniden gönderilebilir, ama gönderilmiş olay yalnızca 7 gün saklanır.

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.
