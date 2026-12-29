# media-jobs servisi — veritabanı şeması

Durum: tablolar açıldı (#353), uçlar yazılıyor. Veritabanı: PostgreSQL, yalnızca `media-jobs` servisine ait (`media_jobs`). Dosyaların kendisi depoda, şifreli durur ([ADR 0016](../../docs/adr/0016-dosya-deposu.md)).

Bu belge `media-jobs` servisinin tablolarını anlatır: görsel işleri ve dosyaların kayıtları. Her dosyanın şifreli anahtarı kendi satırında durur. Başka hiçbir servis bu tablolara erişmez. Kararların gerekçesi [ADR 0015](../../docs/adr/0015-gorsel-isleri-ve-dosyalar.md), uçlar [media-jobs.yaml](../../contracts/openapi/media-jobs.yaml) dosyasında.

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

    tbl_media_jobs {
        uuid id PK
        uuid message_id UK
        uuid conversation_id
        uuid workspace_id
        uuid user_id
        uuid model_id
        uuid requested_model_id "NULL: varsayılan model"
        text kind
        text gateway_model_name "kopya"
        uuid key_id "NULL: anahtar bilinmiyor"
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
        uuid file_id "NULL: başlamadı"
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
        bytea key_encrypted "NULL: silindi"
        text master_key_id "NULL: silindi"
        timestamptz created_at
        timestamptz deleted_at "NULL: silinmemiş"
    }
    tbl_deleted_conversations {
        uuid conversation_id PK
        uuid workspace_id
        timestamptz deleted_at
    }
    tbl_job_cancellations {
        uuid message_id PK
        timestamptz created_at
    }
    tbl_upload_settings {
        boolean id PK "tek satır"
        integer images_per_hour
    }
```

`tbl_outbox`, `tbl_processed_events` ve `tbl_deleted_accounts` diğer servislerdekiyle aynıdır, aşağıda.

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
| `requested_model_id` | uuid | evet | İstekte gelen `model_id`. Boşsa varsayılan görsel modeli istendi. Tekrar eden iş açma isteği bununla karşılaştırılır, çünkü istek aynı gövdeyle gelmelidir. |
| `kind` | text | hayır | Bugün yalnızca `image`. |
| `gateway_model_name` | text | hayır | LiteLLM'e giden model adı, `model`'den **kopya**. İsteğin hangi sağlayıcı anahtarıyla gideceğini de belirler. |
| `key_id` | uuid | evet | İsteğin gittiği sağlayıcı anahtarının `model`'deki kimliği, anahtarın kendisi değil. 25 Aralık 2026'dan önceki işlerde ve kaydı olmayan anahtarda boştur. |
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
| `file_id` | uuid | evet | Üretilecek dosyanın kimliği. Başlatma ucu işi `running` yaparken aynı UPDATE'te yazar, görsel depoya bu kimlikle yazılır. Kayıt sırasında çöken işin depodaki dosyası bununla bulunur. |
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
- `kind`, `status`, `pricing`, `error_code` yalnızca yukarıdaki değerlerden biri olabilir. `kind` bugün yalnızca `image` (CHECK).
- `pricing = token` ise token fiyatları, `expected_output_tokens` ve `typical_input_tokens` dolu, birim alanları boş. `pricing = unit` ise tersi (CHECK).
- `typical_cost <= estimated_cost`, `prompt_bytes` 1 ile 16.000 arasında (CHECK).
- Tutarlar ve sayılar sıfırdan küçük olamaz (CHECK).
- `reserved`, `running` ve `completed` işte `reservation_id` doludur. Başlamış her işte de doludur (`started_at IS NULL OR reservation_id IS NOT NULL`). Yalnızca `reserving`'den kapanan `not_started` işte boş kalır (CHECK).
- `started_at` ile `file_id` birlikte dolar: `(started_at IS NULL) = (file_id IS NULL)`. `running` ve `completed` işte doludur, `reserving`, `reserved` ve `not_started` işte boştur, diğer `failed` işte doludur (CHECK).
- `finished_at`, `cost` ve `platform_cost` yalnızca `completed` ve `failed` işte doludur, iki yönlü: `(status IN ('completed', 'failed')) = (finished_at IS NOT NULL)`. `failed` işte `error_code` doludur, diğerlerinde boştur (CHECK).
- `not_started` işte `cost` ve `platform_cost` 0'dır (CHECK).
- Bu kurallarla geçerli durum birleşimi tam 12 tanedir. Migration testi hepsini sayar.
- Durum yalnızca ileri gider: `reserving` → `reserved` → `running` → `completed` ya da `failed`. `reserving` ve `reserved` iş `failed` (`not_started`) olabilir. Her değişiklik koşullu yazılır (`UPDATE … WHERE status = …`). İki taraf aynı anda yazarsa ilk yazan kazanır, kaybeden hiçbir şey yazmaz.
- Kredi yetmediği (402), harcama sınırı dolduğu (429) ya da çalışma alanı kapandığı (409 `workspace_closed`) için reddedilen işin satırı silinir. Satır sonradan silinmez.
- İş açma ve iptal aynı `message_id` için aynı kilidi alır: `pg_advisory_xact_lock(hashtextextended('media-job:' || message_id, 0))`. İptal izi ile iş satırı böylece aynı anda yazılamaz. Kilit en fazla 2 saniye beklenir (`lock_timeout`), alınamazsa uç 503 döner.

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
| `key_encrypted` | bytea | evet | Dosyanın kendi AES-256 anahtarı, ana anahtarla şifreli. Şifre dosyanın kimliğine bağlıdır, başka bir satıra kopyalanırsa açılmaz. Dosya silinince aynı transaction'da boşaltılır. |
| `master_key_id` | text | evet | Anahtarı şifreleyen ana anahtarın adı (`MEDIA_JOBS_MASTER_KEYS`). `key_encrypted` ile birlikte boşalır. |
| `created_at` | timestamptz | hayır | |
| `deleted_at` | timestamptz | evet | Silinme zamanı. Bu andan sonra dosya hiçbir uçtan verilmez. Depodaki nesne silinince satır da silinir. |

Kurallar:

- `object_key` benzersizdir. `size_bytes` 1 ile 20 MiB (20.971.520) arasında, `width > 0`, `height > 0` (CHECK).
- `deleted_at` boşsa `key_encrypted` ve `master_key_id` doludur, doluysa ikisi de boştur: `(deleted_at IS NULL) = (key_encrypted IS NOT NULL)` (CHECK).
- `content_type` yalnızca üç türden biri olabilir. SVG ve HTML hiçbir zaman kabul edilmez (CHECK).
- `origin` yalnızca `generated` ya da `uploaded` olabilir. `generated` ise `job_id` ve `conversation_id` doludur, `uploaded` ise `job_id` boştur (CHECK).
- `object_key` her zaman `{workspace_id}/{id}`'dir: `object_key = workspace_id::text || '/' || id::text` (CHECK).
- `job_id`'nin FK'si `ON DELETE RESTRICT`. Dosyası olan iş silinemez. İşin son dosya satırı silinirken iş de aynı transaction'da silinir, yalnızca iş bitmişse (`completed` ya da `failed`).

Dosyanın şifreli hali: 1 bayt sürüm, 12 bayt nonce, şifreli bayt ve 16 baytlık doğrulama etiketi. Şifreli hal tam olarak `size_bytes + 29` bayttır. Okurken boyut bundan farklıysa dosya açılmaz. Şifre dosyanın kimliğine bağlıdır. Biri depoda iki dosyanın yerini değiştirirse dosya açılmaz.

Depodaki nesnenin türü her zaman `application/octet-stream` olur ve nesneye metadata yazılmaz. Gerçek tür bu tabloda durur.

Dosya tarayıcıya depo adresiyle verilmez. Tarayıcı dosyayı `media-jobs`'tan ister, servis sahibine bakar, şifreyi çözer ve baytları gönderir. Cevabın güvenlik başlıkları sözleşmede yazıyor.

### Anahtarlar

`media-jobs`'ta `chat`'teki gibi bir veri anahtarı tablosu yok. Her dosyanın anahtarı kendi satırında duruyor (ADR 0016). Böylece dosya silinince anahtarı da gidiyor, depoda kalan bir kopya açılamıyor. Ana anahtar `MEDIA_JOBS_MASTER_KEYS` ayarında durur ve `chat`'inkinden ayrıdır. Ana anahtar değişince bütün satırların `key_encrypted` değeri yeni anahtarla yeniden şifrelenir, dosyalara dokunulmaz.

### `tbl_job_cancellations` — iptal izleri

`chat` iş açılmadan önce iptal isterse buraya bir satır yazılır. Aynı `message_id` için sonradan gelen iş açma isteği `409 job_cancelled` alır. Satır 1 gün sonra silinir. O kadar geç gelen bir istek olamaz, çünkü `chat` isteği en fazla birkaç saniye tekrarlar.

### `tbl_upload_settings` — saatlik yükleme sınırı

Tek satırlık ayar (#1044). `images_per_hour`, bir çalışma alanının bir saatte yükleyebileceği görseldir. 5 ile 300 arasındadır (CHECK). Başlangıç değerini migration yazar: 60. Her yüklemede yeniden okunur, bu yüzden değişiklik hemen geçerli olur. Değişiklik aynı transaction'da `tbl_audit_logs` tablosuna yazılır. O tablonun tanımı bütün servislerde aynıdır ([ADR 0008](../../docs/adr/0008-admin-denetim-kaydi.md)).

### `tbl_deleted_conversations` — kalıcı silinen sohbetler

`conversation.purged` gelince sohbet buraya yazılır. Aynı transaction'da sohbetin dosyaları işaretlenir ve dosyası olmayan bitmiş işleri silinir.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `conversation_id` | uuid | hayır | Birincil anahtar. chat'teki sohbet, FK değildir. |
| `workspace_id` | uuid | hayır | Sohbetin alanı. Yalnızca bu alana ait dosya ve işler silinir. |
| `deleted_at` | timestamptz | hayır | Olayın burada işlendiği zaman. |

- Sohbet silinirken süren bir iş sonra biterse dosyası silme döngüsünün bir sonraki turunda bu listeden bulunur. chat kalıcı silmede bekleyen görseli beklemiyor (#357), bu yüzden bu durum gerçekten olur.
- Satır 90 gün sonra silinir. Sohbetin verisi o kadar geç gelmez (`LATE_DATA_EXPECTED_FOR`).
- Sohbet kimliği tek başına kişisel veri değil. Silinen içeriği göstermez, yalnızca bir şeyin silindiğini gösterir.

### `tbl_outbox`, `tbl_processed_events` ve `tbl_deleted_accounts`

Sütunları `chat` servisindekiyle aynıdır, bkz. [chat şeması](../chat/SCHEMA.md). `media-jobs` `media.completed` ve `media.failed` olaylarını yayınlar. `user.deleted`, `conversation.files_attached` ve `conversation.purged` olaylarını dinler. Gönderilmiş giden olaylar 7 gün sonra silinir, işlenen olayların kimlikleri 90 gün, silinen hesaplar 3 yıl tutulur.

Bir iş `user.deleted`'dan sonra bitebilir. Bu yüzden silinen çalışma alanı `tbl_deleted_accounts`'a yazılır. Silme döngüsü her turda bu listedeki alanlara geç gelen dosyaları işaretler ve dosyasız bitmiş işlerini siler. Listedeki alana yeni iş açılmaz (`409 workspace_closed`) ([saklama süreleri](../../docs/DATA_RETENTION.md), "Silmeden sonra gelen veri").

## Index'ler

| Index | Hangi soru için |
| --- | --- |
| `tbl_media_jobs (message_id)` (UNIQUE kuralı sağlar) | "Bu mesajın işi hangisi?" |
| `tbl_media_jobs (created_at)`, yalnızca `status IN ('reserving', 'reserved')` | "Başlamadan kalmış iş var mı?" (süpürme) |
| `tbl_media_jobs (started_at)`, yalnızca `status = 'running'` | "Süresi geçen iş var mı?" (süpürme) |
| `tbl_media_jobs (finished_at)` | "Son bir saatte kaç iş, nasıl kapandı?" (worker'ın ölçümleri) |
| `tbl_media_jobs (workspace_id)` | Hesap silinince |
| `tbl_media_files (job_id)` | "Bu işin dosyaları hangileri?" (`getJobByMessage`, FK) |
| `tbl_media_files (workspace_id)`, `tbl_media_files (conversation_id)` | Hesap ve sohbet silinince |
| `tbl_media_files (deleted_at)`, yalnızca `deleted_at IS NOT NULL` | "Nesnesi silinecek dosya var mı?" (silme döngüsü) |
| `tbl_job_cancellations (created_at)` | 1 günden eski izlerin silinmesi |
| `tbl_outbox (next_attempt_at)`, yalnızca `published_at IS NULL` | Gönderilecek olaylar |

Açık işlerin sayısı (genel sınır) iki kısmi index'ten ayrı ayrı sayılıp toplanır: `reserving` ve `reserved`, sonra `running`. Tek bir `status IN (…)` sayımı bütün tabloyu tarar.

## Akışlar

### İş açma, başlatma ve iptal
Uçlar ve sıraları [media-jobs.yaml](../../contracts/openapi/media-jobs.yaml) dosyasında. Kısaca: iş açma satırı `reserving` yazar, `billing`'den yer ayırır ve işi `reserved` yapar. Başlatma metni alır, işi `running` yapar ve görseli üreten görevi başlatır. İptal başlamamış işi `failed` (`not_started`) yapar ve rezervi iptal eder.

### Görselin üretilmesi
1. Görev LiteLLM'in görsel ucunu çağırır. İsteği kendiliğinden tekrarlamaz.
2. Görsel 20 MiB'tan büyük değilse kendi anahtarıyla şifrelenir ve depoya işin `file_id`'siyle (`{workspace_id}/{file_id}`) yazılır.
3. Tek bir transaction'da önce iş koşullu olarak `completed` yapılır ve tutarlar dolar (`UPDATE … WHERE status = 'running' RETURNING`). Satır dönerse dosya satırı eklenir ve `media.completed` giden kutusuna yazılır. Satır dönmezse transaction geri alınır ve iş yeniden okunur:
   - İş `completed` ve dosya satırı varsa önceki denemenin commit'i olmuştur. Başarıdır, olay tektir.
   - İş başka bir sonuçla kapanmışsa (süpürüldüyse) görev yazdığı dosyayı depodan siler.
   - Commit'in sonucu belirsizse (bağlantı koptu) dosya silinmez, sonraki deneme yeniden okur. Commit olduysa satır vardır. Olmadıysa iş süpürülür ve dosya onunla silinir.
   - Tekrar denemeler aynı şifreli baytı ve aynı kilitli anahtarı kullanır. Depoya bir kez yazılmış dosya yeniden şifrelenmez.
   - Kısıt ihlali gibi tekrarla düzelmeyen hatalar tekrar denenmez.
4. Sağlayıcı hata verirse iş `failed` olur ve `media.failed` yazılır. Görsel geldikten sonra çıkan her hata `save_failed`'dir: bilinmeyen tür, 20 MiB'ı aşma, şifreleme, depo ya da veritabanı. Hata yolunda da önce işin durumu koşullu yazılır. Dosya yalnızca iş `failed` olarak kapandıysa depodan silinir. Yeniden okumada iş `completed` çıkarsa önceki kayıt commit olmuştur, dosyaya dokunulmaz.
5. Görevde beklenmeyen bir hata olursa iş hemen kapatılır. Görsel geldiyse `save_failed`, gelmediyse `interrupted` olur. İş süpürmeye bırakılmaz.

Her sonucun tutarı [contracts/events/README.md](../../contracts/events/README.md)'deki tabloda.

### Süpürme (`media-jobs-worker`, dakikada bir)
İki ayrı döngüdür. Biri yavaşlarsa (ör. `billing` cevap vermezse) öteki aksamaz.

- 2 dakikadan eski `reserving` ve `reserved` iş önce `failed` (`not_started`) olur ve olay yazılır. Commit'ten sonra rezervi `billing`'den iptal edilir. İptal yetişmezse ya da başarısız olursa rezerv süresi dolunca düşer. `billing` `media.failed` (`not_started`) olayını da iptal gibi işler (#355).
- Başlamasının üzerinden 6 dakika geçen `running` iş `failed` (`interrupted`) olur. Sağlayıcı ücret almış olabileceği için `platform_cost` tipik tutardır. Görev dosyayı depoya yazmış ama kaydedememiş olabilir, süpürme bu yüzden commit'ten sonra `file_id`'deki nesneyi de siler. Olmayan nesne başarı sayılır.
- Görevin son tarihi başlangıçtan 280 saniye sonradır. Sağlayıcı en fazla 180 saniye beklenir. Depoya yazma ancak yazmaya ve kayda yetecek süre kaldıysa başlar. Kayıt denemeleri son tarihe kadar sürer. Görev en geç yaklaşık 285. saniyede biter, süpürme 360. saniyede başlar. Bu yüzden çalışan bir görev süpürmeye yakalanmaz.

### Kapanış
1. Kapanış başlayınca yeni görsel alınmaz (`startJob` 503 döner, iş `reserved` kalır).
2. Sağlayıcıyı bekleyen görev varsa en çok 15 saniye beklenir. Görseli bu sürede gelen iş normal kaydedilir. Medyan görsel yaklaşık 10 saniye sürdüğü için dağıtımda süren görsellerin çoğu kurtulur. Görev yoksa beklenmez.
3. Süre dolunca hâlâ bekleyen görevler kesilir ve `failed` (`interrupted`) olur. Kapanıştan sonra başlayan görev sağlayıcıyı hiç çağırmaz.
4. Kayıtlar 50 saniye beklenir. Bu, pencerenin son anında gelen görselin de depoya yazılıp kaydedilmesine yeter. Yetişmeyen görev iptal edilir ve hiçbir şey yazmaz, o işi süpürme kapatır.

Toplam: HTTP'nin boşalması 10, pencere 15, kayıt 50, iptal 1 ve 5 saniye pay, 81 saniye. Docker'ın bekleme süresi 90 saniye. Canlıdaki orkestratörünki de en az 90 saniye olmalı.

### Dosyanın silinmesi
Sıra değişmez (ADR 0016):

1. Tek bir transaction'da `deleted_at` dolar, `key_encrypted` ve `master_key_id` boşalır. Dosya o anda okunamaz, depoya ulaşılamasa bile.
2. Depodaki nesne silinir. Olmayan nesne başarı sayılır.
3. Satır silinir.

Birinci adımı olayın işleyicisi, olayla aynı transaction'da yapar. Silmenin anı odur. İkinci ve üçüncü adımı `media-jobs-worker`'ın silme döngüsü 10 dakikada bir yapar (`FILE_CLEANUP_EVERY`, `application/file_cleanup.py`). Döngü depo çağrısı sürerken transaction açık tutmaz. İki worker kopyası aynı dosyayı alırsa ikisi de zararsızdır.

Satır hiçbir zaman nesneden önce silinmez. Depoya ulaşılamazsa satır anahtarsız kalır ve bir sonraki tur yeniden dener.

Bir işin nesnesi depoya yazılıp satırı hiç kaydedilmeyebilir. Hesap silinince bu tür nesneler de gitmeli. Bu yüzden ayrı bir döngü, silinmesinin üzerinden 1 saat geçmemiş hesapların `{workspace_id}/` önekini 10 dakikada bir listeler (`CLOSED_PREFIX_LISTED_FOR`). Satırı olmayan `{workspace_id}/{uuid}` nesnelerini siler. Başka biçimdeki anahtarlara dokunmaz. İş en geç 6 dakikada süpürüldüğü için geç yazılan nesne de bu sürede bulunur.

Günde bir de bütün depo listelenir (`application/orphan_check.py`). 24 saatten eski, `{uuid}/{uuid}` biçiminde ve satırı olmayan nesneler sahipsiz sayılır. Kontrolün freni var. Veritabanında hiç dosya yokken depoda aday varsa ya da adayların yarısından fazlası sahipsizse (en az 10 adayla) tur durur ve log'a hata yazar (`files.orphan_check_stopped`). Bir turda en fazla 1000 nesne silinir. `MEDIA_JOBS_DELETE_ORPHANS` kapalıyken kontrol yalnızca sayar (`files.orphans_found`). Liste 45 saniyelik tura sığmazsa tur yarım kalır (`files.orphan_check_incomplete`). Bugünkü depo için bu sorun değil, depo büyüyünce listeyi turlara bölmem gerekecek.

## Verilen kararlar
- Görsel isteği sohbetin içinde yapılır. İş bir `chat` cevap mesajına bağlıdır.
- İstek metni yalnızca `chat`'te durur. Burada yalnızca görseli üreten görevin belleğinde bulunur.
- `billing`'e dokunan her iş tek bir `media.*` olayıyla biter.
- Fiyat iş açılırken kopyalanır. Kullanıcıdan yalnızca tamamlanan görselin tutarı düşer.
- Dosyaların tek sahibi bu servistir ve dosyalar şifrelidir. Her dosyanın kendi anahtarı vardır.
- İşin süre sınırı görselde 5 dakika. Video henüz yok.
- Birim fiyatlı modelde olaydaki `unit_count` tamamlanan işin dosya sayısıdır (`len(file_ids)`), ayrı bir sütun gerekmez.

## Açık sorular
- Bir istekte birden çok görsel gelirse `file_id` ya `uuid[]` olacak ya da kimlikler sırayla türetilecek. Bugün bir istek tek görsel üretiyor.
- Reddedilen görsel isteğinin ücreti var mı? Bu ancak OpenAI'ın kullanım panelinden görülür, gerçek anahtarla yapılacak denemede bakılacak (ADR 0010, "Gerçek anahtarlar gelince yapılacaklar"). O zamana kadar red, tipik giriş tutarı kadar platform giderine yazılıyor, kullanıcıdan alınmıyor.
- fal.ai'nin anahtarı nerede duracak? fal.ai yayından sonra geliyor, karar o zaman.
