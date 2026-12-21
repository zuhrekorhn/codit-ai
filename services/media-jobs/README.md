# media-jobs servisi

Durum: veritabanı tasarımı [SCHEMA.md](SCHEMA.md) dosyasında, HTTP sözleşmesi `contracts/openapi/media-jobs.yaml` dosyasında. Servis görseli LiteLLM'den istiyor (#354), yerelde LiteLLM'in sahte görsel modelleri cevap veriyor: iş açılıyor, krediden yer ayrılıyor, görsel üretilip şifreli olarak depoya yazılıyor ve kullanıcı onu kendi sitemizden indirebiliyor. Gerçek OpenAI anahtarıyla deneme yapılmadı. Kredinin düşmesi ve sohbete bağlanması #355'te, silme #356'da, arayüz ve yaklaşık kredi ucu (`estimateMedia`) #357'de gelecek.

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
| `LITELLM_URL` | yok | Görsellerin istendiği LiteLLM. Compose'da `http://litellm:4000`. |
| `LITELLM_MASTER_KEY` | yok | LiteLLM'in anahtarı, model servisininkiyle aynı (ADR 0010). `.env`'den gelir. |
| `MEDIA_JOBS_MAX_RUNNING` | 10 | Bir süreçte aynı anda üretilen görsel. Fazlası 503 alır. |
| `MEDIA_JOBS_MAX_OPEN_JOBS` | 50 | Bütün kopyalarda açık iş. Fazlası 503 alır. |
| `MEDIA_JOBS_MAX_DOWNLOADS` | 12 | Bir süreçte aynı anda indirilen dosya. |

## Görsel sağlayıcı

Servis görseli LiteLLM'in `/v1/images/generations` ucundan ister (`adapters/litellm_images.py`). Hangi modelin kullanılacağını model servisindeki görsel kuralı seçer. Görsel denemek için LiteLLM de açık olmalı (`--profile llm`). Kapalıysa iş `failed` (`provider_error`) olur, ücret yazılmaz.

Yerelde görseli LiteLLM'in sahte modelleri üretir. `fake-image` açık gelir ve kuralda odur. Hataları denemek için diğerlerinden birini panelde açıp görsel kuralına seçerim:

| Model | İşin sonucu |
| --- | --- |
| `fake-image` | `completed`. Tek renkli bir PNG ve token sayıları gelir. |
| `fake-image-no-usage` | `completed`. Token sayısı gelmez, tutar tahminle hesaplanır. |
| `fake-image-reject` | `failed` (`rejected`). |
| `fake-image-slow` | `completed`, 40 saniye sonra. |
| `fake-image-error`, `fake-image-busy` | `failed` (`provider_error`). |
| `fake-image-cut` | `failed` (`provider_error`). LiteLLM kesilen bağlantıyı da `500` ile bildirir, sağlayıcının hatasından ayırt edilemez (ADR 0010). |
| `fake-image-hang` | `failed` (`timeout`), 180 saniye sonra. |

LiteLLM'in hangi cevabının hangi sonuca gittiği `contracts/events/README.md`'deki "Hata kodları" tablosunda. Her çağrı log'a tek satır yazar: `media.provider_answered` (`status`, `error_type`, `duration_ms`, `sent`, `outcome`). 401, 403 ve 404 ERROR'dur: anahtar ya da model adı yanlış, her iş düşer.

Görselde tekrar yok: ne bu servis ne LiteLLM tekrar dener, yoksa bir görselin parası iki kez ödenebilirdi. OpenAI'ın dakikalık görsel sınırı dolarsa `429` gelir, iş `provider_error` olur. `MEDIA_JOBS_MAX_RUNNING`'i bu sınıra göre seçerim. LiteLLM askıda kalırsa devre açılmaz (yalnızca ağ hatası açar), her iş 180 saniyede `timeout` olur.

## Kapanış

Kapanışta yeni görsel alınmaz. Sağlayıcıyı bekleyen görsellere 15 saniye tanınır, kayıtlar 50 saniye beklenir (`SCHEMA.md`, "Kapanış"). Docker'ın bekleme süresi 90 saniye. Canlıdaki orkestratörün bekleme süresi de en az 90 saniye olmalı, yoksa süren görseller yarıda öldürülür ve süpürme onları 6 dakika sonra kapatır.

## Uçtan uca deneme

Bütün profiller açıkken repo kökünden:

```
uv run python scripts/media_jobs_check.py
```

Betik `chat`'in yerine bir iş açar ve başlatır, test kullanıcısıyla görseli indirir ve başka çalışma alanından aynı dosyanın 404 aldığına bakar. Para harcanmaz. Kredi yetmezse 402 alır ve ne yapılacağını yazar.

İki durum elle denenir:

- **Çökme.** Görsel kuralına `fake-image-hang`'i seçip betiği çalıştırırım. Betik 30 saniye bekleyip "iş bitmedi" der. O sırada `docker compose kill media-jobs` ile süreci öldürürüm. İş başladıktan 6 dakika sonra `media-jobs-worker` onu `failed` (`interrupted`) yapar ve depoya yazılmış olabilecek nesneyi siler.
- **Süre.** Kuralda `fake-image-hang` varken betiği çalıştırıp bırakırım. İş yaklaşık 3 dakika sonra `failed` (`timeout`) olur.

Denemeden sonra görsel kuralını yine `fake-image`'a çeviririm.

İşin durumunu `media_jobs` veritabanından okurum:

```sql
SELECT status, error_code, started_at, finished_at FROM tbl_media_jobs ORDER BY created_at DESC LIMIT 5;
```

Ölçümler ve panodaki kartlar `infra/README.md`'de, "Görsel işleri" bölümünde.

## Bellek

Bir API süreci en kötü durumda yaklaşık 1,2 GiB bellek tutar. Şifre çözülürken şifreli ve açık bayt birlikte durur, yani 12 indirmenin her biri en çok 40 MiB tutar. 10 görsel işinin her biri de LiteLLM'in cevabı okunurken en çok 74 MiB tutar: base64 gövde (27 MiB), onun metin hali (27 MiB) ve çözülmüş görsel (20 MiB). Adapter görseli verince ilk ikisi bırakılır, kayıtta ham ve şifreli bayt için 40 MiB kalır. Gerçek görseller 1-3 MiB olduğu için bugün birkaç on MiB kullanır. Kopyaların belleğini staging'de bu sayıya göre ayarlayacağım.

## Ara dönem (#355'e kadar)

Görsel üretiliyor ama parası henüz düşmüyor. Bu bilerek böyle, #355'te düzelecek:

- Kullanıcının kredisinden yer ayrılır ama düşülmez. Rezervin süresi dolunca yer geri gelir. Kullanım kaydı da yazılmaz.
- `media.completed` ve `media.failed` olaylarını `billing`, `usage` ve `chat` henüz tanımıyor. Olaylar üçünün de ölü mektup kuyruğuna (`*.events.dlq`) gider, log'da `consumer.no_handler` hatası görünür.
- `billing`'in defter kontrolü bu işler için `missing_result` yazar (`source=media`). Ayrılan yerler süreleri dolana kadar günlük frende sayılır. Çok görsel denersem ücretsiz fren erken dolabilir.
- Ölü mektup kuyruklarındaki olayları silmem. #355'te onları kuyruklarına geri taşıyacağım, o zaman kredi düşer ve kayıt yazılır. `docker compose down -v` bu kuyrukları da siler. Olay kaybolursa `tbl_outbox`'tan yeniden gönderilebilir, ama gönderilmiş olay yalnızca 7 gün saklanır.

Kurallar ve servis içi klasör yapısı için [docs/CONTRIBUTING.md](../../docs/CONTRIBUTING.md) dosyasına bakın.
