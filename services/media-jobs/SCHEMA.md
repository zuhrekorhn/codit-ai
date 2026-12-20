# media-jobs servisi — veritabanı şeması

Durum: tasarım, tabloları #353'te açacağım. Veritabanı: PostgreSQL, yalnızca `media-jobs` servisine ait (`media_jobs`). Dosyaların kendisi depoda, şifreli durur (#352).

Bu belge `media-jobs` servisinin tablolarını anlatır: görsel işleri, dosyaların kayıtları ve dosyaları şifreleyen anahtarlar. Başka hiçbir servis bu tablolara erişmez. Kararların gerekçesi [ADR 0015](../../docs/adr/0015-gorsel-isleri-ve-dosyalar.md), uçlar [media-jobs.yaml](../../contracts/openapi/media-jobs.yaml) dosyasında.

21 Aralık'ta şemayı fal.ai'nin "işi ver, ara ara sor" düzeninden OpenAI'ın tek istekte cevap veren düzenine çevirdim. fal.ai gelince sağlayıcının iş numarası ve durum sorgusu için sütun ekleyeceğim.

## Temel fikir

- **Görsel sohbetin içinde istenir.** Ayşe "Görsel oluştur" modunda "bir kedi çiz" yazar. `chat` cevap mesajının kimliğini üretir ve `media-jobs`'tan o mesaj için yer ayırmasını ister.
- **İş iki adımda açılır.** Önce yer ayrılır, metin gelmez. `chat` mesajları yazınca metni başlatma ucuyla gönderir.
- **İstek metni burada saklanmaz.** Metin yalnızca görseli üreten görevin belleğinde durur.
- **Sağlayıcıyı bu servis çağırır.** Bugün LiteLLM üzerinden OpenAI. Yeni sağlayıcı yeni bir adapter demektir.
- **Kredi `billing`'dedir.** İşten önce rezerv istenir. Kredi yetmezse iş açılmaz ve satır kalmaz.
- **Dosyalar şifrelidir.** Depo yalnızca şifreli baytı görür.

Örnek: Ayşe 10:00:00'da kare, orta kaliteli bir görsel ister. İş `reserving` olarak yazılır, `billing` 0,05 dolarlık yer ayırır, iş `reserved` olur. `chat` mesajları yazar ve metni gönderir, iş `running` olur. 10:00:10'da görsel gelir, şifrelenip depoya yazılır. Tek bir transaction'da dosya satırı eklenir, iş `completed` olur ve `media.completed` giden kutusuna yazılır. `chat` görseli mesaja bağlar, `billing` 0,0436 doları kesinleştirir, `usage` kaydeder.

## Genel çizim

```mermaid
erDiagram
    tbl_media_jobs ||--o{ tbl_media_files : "üretir"
    tbl_data_keys ||--o{ tbl_media_files : "şifreler"

    tbl_media_jobs {
        uuid id PK
        uuid message_id UK
        uuid conversation_id
        uuid workspace_id
        uuid user_id
        uuid model_id
        text kind
        text gateway_model_name "kopya"
        jsonb options
        text size "kopya"
        int width "kopya"
        int height "kopya"
        int prompt_bytes
        text status
        text error_code "NULL: hata yok"
        uuid reservation_id "NULL: henüz yok"
        int max_duration_seconds
        text pricing
        bigint input_per_mtok "kopya"
        bigint output_per_mtok "kopya"
        text unit "kopya"
        bigint unit_price "kopya"
        int expected_output_tokens "kopya, NULL: birim fiyatı"
        int typical_input_tokens "kopya, NULL: birim fiyatı"
        bigint estimated_cost
        bigint typical_cost
        int input_tokens "NULL: bilinmiyor"
        int output_tokens "NULL: bilinmiyor"
        bigint cost "NULL: bitmedi"
        bigint platform_cost "NULL: bitmedi"
        text_array cost_notes
        bool usage_estimated
        timestamptz created_at
        timestamptz started_at "NULL: başlamadı"
        timestamptz finished_at "NULL: sürüyor"
    }
    tbl_media_files {
        uuid id PK
        uuid job_id FK "NULL: yüklenen dosya"
        uuid workspace_id
        uuid conversation_id "NULL: sohbete bağlanmadı"
        text origin
        text object_key UK
        text content_type
        bigint size_bytes
        int width
        int height
        uuid data_key_id FK
        timestamptz created_at
        timestamptz deleted_at "NULL: silinmemiş"
    }
    tbl_data_keys {
        uuid id PK
        text master_key_id
        bytea key_encrypted
        timestamptz created_at
        timestamptz retired_at "NULL: kullanımda"
    }
    tbl_job_cancellations {
        uuid message_id PK
        timestamptz created_at
    }
```

`tbl_outbox` ve `tbl_processed_events` `chat`'tekiyle aynıdır, aşağıda.

## Tablolar

### `tbl_media_jobs` — işler

Her görsel isteği için bir satır. İşin anlık durumunu tutar, bu yüzden durumu değişir.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. `billing` rezervinde ve `usage` kaydında `ref_id`. |
| `message_id` | uuid | hayır | `chat`'teki cevap mesajı. Benzersiz, iç uçların doğal anahtarı. FK değildir. |
| `conversation_id` | uuid | hayır | Sohbet kalıcı silinince dosyalar bununla bulunur. |
| `workspace_id` | uuid | hayır | Misafir görsel oluşturamadığı için hep doludur. |
| `user_id` | uuid | hayır | İsteyen kullanıcı. |
| `model_id` | uuid | hayır | Gerçekte kullanılan model. |
| `kind` | text | hayır | Bugün yalnızca `image`. |
| `gateway_model_name` | text | hayır | LiteLLM'deki model adı, katalogdan **kopya**. |
| `options` | jsonb | hayır | `{"aspect": …, "quality": …}`. Yalnızca sabit değerler, metin **yazılmaz**. |
| `size`, `width`, `height` | text, integer, integer | hayır | Sağlayıcıya gidecek boyut (ör. `1024x1024`), katalogdaki boyut tablosundan **kopya**. |
| `prompt_bytes` | integer | hayır | `chat`'in bildirdiği metnin UTF-8 bayt sayısı. Metin değil, yalnızca sayı. Başlatma ucu metnin bundan uzun olmadığına bakar. |
| `status` | text | hayır | `reserving`, `reserved`, `running`, `completed`, `failed`. |
| `error_code` | text | evet | `failed` işte dolu: `provider_error`, `timeout`, `rejected`, `interrupted`, `not_started`, `save_failed`. |
| `reservation_id` | uuid | evet | `billing`'in rezerv kimliği. `reserving` durumunda boştur. |
| `max_duration_seconds` | integer | hayır | Rezerve bildirilen süre sınırı, bugün 300. |
| `pricing` | text | hayır | `token` ya da `unit`. |
| `input_per_mtok`, `output_per_mtok` | bigint | evet | Token fiyatının **kopyası**. `pricing = token` ise dolu. |
| `unit`, `unit_price` | text, bigint | evet | Birim fiyatının **kopyası**. `pricing = unit` ise dolu. |
| `expected_output_tokens` | integer | evet | Boyut tablosundaki görsel token'ı, **kopya**. `pricing = unit` ise boş. |
| `typical_input_tokens` | integer | evet | Tipik metin token'ı (200 ile `prompt_bytes + 50`'nin küçüğü), **kopya**. `pricing = unit` ise boş. |
| `estimated_cost` | bigint | hayır | Rezervdeki en kötü durum: `prompt_bytes + 50` metin token'ı ve görselin token'ı. Bayt düzeyindeki tokenizer'da token sayısı bayt sayısını geçmez. |
| `typical_cost` | bigint | hayır | Tipik metin token'ı ve görselin token'ı. `estimated_cost`'tan büyük olamaz. Süre dolan işin platform gideri ve sayısı gelmeyen işin tutarı budur. |
| `input_tokens`, `output_tokens` | integer | evet | Sağlayıcının bildirdiği sayılar. Bildirmediyse boş. |
| `cost` | bigint | evet | Olaydaki `cost`. İş bitince dolar. |
| `platform_cost` | bigint | evet | Olaydaki `platform_cost`. İş bitince dolar. |
| `cost_notes` | text[] | hayır | Olaydaki `cost_notes`, başta boş liste. |
| `usage_estimated` | boolean | hayır | Token sayısı tablodan geldi. |
| `created_at` | timestamptz | hayır | |
| `started_at` | timestamptz | evet | Başlatma ucunun işi `running` yaptığı an. Süpürme bundan sayar. |
| `finished_at` | timestamptz | evet | İşin bittiği an. |

Kurallar:

- `message_id` benzersizdir (UNIQUE). Bir cevap için tek iş olur.
- `kind`, `status`, `pricing`, `error_code` yalnızca yukarıdaki değerlerden biri olabilir (CHECK).
- `pricing = token` ise token fiyatları, `expected_output_tokens` ve `typical_input_tokens` dolu, birim alanları boş. `pricing = unit` ise tersi (CHECK).
- `typical_cost <= estimated_cost`, `prompt_bytes` 1 ile 16.000 arasında (CHECK).
- Tutarlar ve sayılar sıfırdan küçük olamaz (CHECK).
- `reserved` ve `running` işte `reservation_id` doludur. `running` işte `started_at` doludur (CHECK).
- `completed` ve `failed` işte `finished_at`, `cost` ve `platform_cost` doludur. `failed` işte `error_code` doludur, diğerlerinde boştur (CHECK).
- Durum yalnızca ileri gider: `reserving` → `reserved` → `running` → `completed` ya da `failed`. `reserving` ve `reserved` iş `failed` (`not_started`) olabilir. Her değişiklik koşullu yazılır (`UPDATE … WHERE status = …`). İki taraf aynı anda yazarsa ilk yazan kazanır, kaybeden hiçbir şey yazmaz.
- Kredi yetmediği için reddedilen işin satırı silinir. Satır sonradan silinmez.

### `tbl_media_files` — dosyalar

Her dosya için bir satır. Dosyanın kendisi depoda şifreli durur.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Dosya kimliği. `media.completed` ile `chat`'e gider, mesajın parçasında durur. |
| `job_id` | uuid | evet | Dosyayı üreten iş. FK. Yüklenen dosyada boştur (6. adım). |
| `workspace_id` | uuid | hayır | Dosyanın sahibi olan çalışma alanı. Erişim buna göre denetlenir. |
| `conversation_id` | uuid | evet | Dosyanın bağlı olduğu sohbet. Üretilen görselde hep dolu. Yüklenen dosya mesaja bağlanana kadar boş. |
| `origin` | text | hayır | `generated` ya da `uploaded`. |
| `object_key` | text | hayır | Depodaki ad: `{workspace_id}/{id}`. Kişisel veri taşımaz. |
| `content_type` | text | hayır | `image/png`, `image/jpeg` ya da `image/webp`. |
| `size_bytes` | bigint | hayır | Şifresiz boyut. |
| `width`, `height` | integer | hayır | Piksel. |
| `data_key_id` | uuid | hayır | Dosyayı şifreleyen veri anahtarı. FK. |
| `created_at` | timestamptz | hayır | |
| `deleted_at` | timestamptz | evet | Silinme zamanı. Silinen dosyanın baytları depodan da kaldırılır. |

Kurallar:

- `object_key` benzersizdir. `size_bytes > 0`, `width > 0`, `height > 0`.
- `content_type` yalnızca üç türden biri olabilir. SVG ve HTML hiçbir zaman kabul edilmez (CHECK).
- `origin = generated` ise `job_id` ve `conversation_id` doludur (CHECK).

Dosyanın şifreli hali: 1 bayt sürüm, 12 bayt nonce, şifreli bayt ve 16 baytlık doğrulama etiketi. Şifre dosyanın kimliğine bağlıdır. Biri depoda iki dosyanın yerini değiştirirse dosya açılmaz.

Dosya tarayıcıya depo adresiyle verilmez. Tarayıcı dosyayı `media-jobs`'tan ister, servis sahibine bakar, şifreyi çözer ve baytları gönderir. Cevabın güvenlik başlıkları sözleşmede yazıyor.

### `tbl_data_keys` — veri anahtarları

`chat`'teki tabloyla aynıdır ([chat şeması](../chat/SCHEMA.md), ADR 0009). Ana anahtar `MEDIA_JOBS_MASTER_KEYS` ayarında durur ve `chat`'inkinden ayrıdır.

### `tbl_job_cancellations` — iptal izleri

`chat` iş açılmadan önce iptal isterse buraya bir satır yazılır. Aynı `message_id` için sonradan gelen iş açma isteği `409 job_cancelled` alır. Satır 1 gün sonra silinir. O kadar geç gelen bir istek olamaz, çünkü `chat` isteği en fazla birkaç saniye tekrarlar.

### `tbl_outbox` ve `tbl_processed_events`

Sütunları `chat` servisindekiyle aynıdır, bkz. [chat şeması](../chat/SCHEMA.md). `media-jobs` `media.completed` ve `media.failed` olaylarını yayınlar. `user.deleted` olayını dinler, sohbet silme olayı #356'da eklenecek. Gönderilmiş giden olaylar 7 gün sonra silinir.

## Index'ler

| Index | Hangi soru için |
| --- | --- |
| `tbl_media_jobs (message_id)` (UNIQUE kuralı sağlar) | "Bu mesajın işi hangisi?" |
| `tbl_media_jobs (created_at)`, yalnızca `status IN ('reserving', 'reserved')` | "Başlamadan kalmış iş var mı?" (süpürme) |
| `tbl_media_jobs (started_at)`, yalnızca `status = 'running'` | "Süresi geçen iş var mı?" (süpürme) |
| `tbl_media_jobs (workspace_id)` | Hesap silinince |
| `tbl_media_files (workspace_id)`, `tbl_media_files (conversation_id)` | Hesap ve sohbet silinince |
| `tbl_outbox (next_attempt_at)`, yalnızca `published_at IS NULL` | Gönderilecek olaylar |

## Akışlar

### İş açma, başlatma ve iptal
Uçlar ve sıraları [media-jobs.yaml](../../contracts/openapi/media-jobs.yaml) dosyasında. Kısaca: iş açma satırı `reserving` yazar, `billing`'den yer ayırır ve işi `reserved` yapar. Başlatma metni alır, işi `running` yapar ve görseli üreten görevi başlatır. İptal başlamamış işi `failed` (`not_started`) yapar ve rezervi iptal eder.

### Görselin üretilmesi
1. Görev LiteLLM'in görsel ucunu çağırır. İsteği kendiliğinden tekrarlamaz.
2. Görsel gelince şifrelenir ve depoya yazılır.
3. Tek bir transaction'da dosya satırı eklenir, iş `completed` olur, tutarlar dolar ve `media.completed` giden kutusuna yazılır. Yazma koşulludur. İş bu arada süpürülmüşse görev yazdığı dosyayı depodan siler.
4. Sağlayıcı hata verirse iş `failed` olur ve `media.failed` yazılır. Görsel geldi ama kaydedilemezse kod `save_failed`'dir, sağlayıcının ücreti `cost`'a yazılır.

Her sonucun tutarı [contracts/events/README.md](../../contracts/events/README.md)'deki tabloda.

### Süpürme (`media-jobs-worker`, dakikada bir)
- 2 dakikadan eski `reserving` işin rezervi `billing`'den iptal edilir. 2 dakikadan eski `reserving` ve `reserved` iş `failed` (`not_started`) olur ve olay yayınlanır.
- Başlamasının üzerinden 6 dakika geçen `running` iş `failed` (`interrupted`) olur. Sağlayıcı ücret almış olabileceği için `platform_cost` tipik tutardır.
- LiteLLM'in bekleme sınırı, depoya yazma ve commit birlikte 5 dakikadan kısadır. Bu yüzden çalışan bir görev süpürmeye yakalanmaz.

## Verilen kararlar
- Görsel isteği sohbetin içinde yapılır. İş bir `chat` cevap mesajına bağlıdır.
- İstek metni yalnızca `chat`'te durur. Burada yalnızca görseli üreten görevin belleğinde bulunur.
- `billing`'e dokunan her iş tek bir `media.*` olayıyla biter.
- Fiyat iş açılırken kopyalanır. Kullanıcıdan yalnızca tamamlanan görselin tutarı düşer.
- Dosyaların tek sahibi bu servistir ve dosyalar şifrelidir.
- İşin süre sınırı görselde 5 dakika. Video henüz yok.

## Açık sorular
- Dosyalar ne kadar saklanacak? Önerim: sohbet durdukça. Karar #352'de, `docs/DATA_RETENTION.md`'ye yazılacak.
- Tek bir sohbet silinince dosyalar nasıl silinecek? `chat`'in yeni olayı #356'da.
- Reddedilen görsel isteğinin ücreti var mı? #354'te bakacağım.
- fal.ai'nin anahtarı nerede duracak? fal.ai yayından sonra geliyor, karar o zaman.
