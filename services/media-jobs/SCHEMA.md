# media-jobs servisi — veritabanı şeması

Durum: tasarım, tabloları henüz açmadım (Faz 8). Veritabanı: PostgreSQL, yalnızca `media-jobs` servisine ait (`media_jobs`). Dosyaların kendisi MinIO'da durur.

Bu belge `media-jobs` servisinin tablolarını anlatır: görsel ve video işleri ve üretilen dosyaların kayıtları. Başka hiçbir servis bu tablolara erişmez.

## Temel fikir

- **Görsel ve video sohbetin içinde istenir.** Ayşe sohbete "bir kedi resmi çiz" yazar. `chat` cevap mesajını açar ve `media-jobs`'tan o mesaj için bir iş ister.
- **İş asenkrondur.** Üretim saniyeler ya da dakikalar sürer. İş sağlayıcıya verilir, durumu ara ara sorulur, bitince dosya MinIO'ya kaydedilir.
- **İstek metni burada saklanmaz.** Mesaj içeriği kural gereği yalnızca `chat`'te ve şifreli durur. `media-jobs` metni yalnızca sağlayıcıya iletmek için kullanır; tabloda hangi mesaja ait olduğu (`message_id`) durur.
- **Sağlayıcıyı bu servis çağırır.** fal.ai ve LiteLLM üzerinden çalışan görsel modelleri ayrı adapter'lardır. Yeni sağlayıcı yeni bir adapter demektir; tablolar değişmez.
- **Kredi ve plan izni `billing`'dedir.** İşten önce `billing`'den rezerv istenir. Plan görsele izin vermiyorsa ya da kredi yetmiyorsa iş açılmaz.

Örnek: Ayşe (Pro plan) 10:00'da 2 görsel ister. Rezerv alınır, iş fal.ai'ye gider. 10:00:18'de görseller hazır olur, MinIO'ya kaydedilir. `media.completed` olayıyla `chat` görselleri cevap mesajına bağlar, `billing` krediyi kesinleştirir, `usage` maliyeti kaydeder.

## Genel çizim

```mermaid
erDiagram
    tbl_media_jobs ||--o{ tbl_media_files : "üretir"

    tbl_media_jobs {
        uuid id PK
        uuid workspace_id
        uuid user_id
        uuid message_id
        uuid model_id
        text kind
        text gateway "kopya"
        text gateway_model_name "kopya"
        jsonb options
        uuid reservation_id
        text status
        text provider_request_id "NULL: henüz gönderilmedi"
        text error_code "NULL: hata yok"
        text unit
        int requested_count
        int produced_count "NULL: bitmedi"
        bigint unit_price "kopya"
        bigint cost "NULL: bitmedi"
        timestamptz created_at
        timestamptz submitted_at "NULL: henüz gönderilmedi"
        timestamptz last_checked_at "NULL: hiç sorulmadı"
        timestamptz finished_at "NULL: sürüyor"
    }
    tbl_media_files {
        uuid id PK
        uuid job_id FK
        uuid workspace_id
        text object_key
        text content_type
        bigint size_bytes
        int width "NULL: bilinmiyor"
        int height "NULL: bilinmiyor"
        int duration_ms "NULL: görsel"
        timestamptz created_at
        timestamptz deleted_at "NULL: silinmemiş"
    }
    tbl_outbox {
        uuid id PK "event_id"
        text event_type
        jsonb payload
        integer event_version
        text traceparent
        timestamptz created_at
        timestamptz published_at "NULL: henüz gönderilmedi"
        integer attempts
        timestamptz next_attempt_at
    }
```

## Tablolar

### `tbl_media_jobs` — işler

Her görsel ya da video isteği için bir satır. Bir işin anlık durumunu tutar, bu yüzden durumu değişir (billing'deki rezerv gibi).

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. `billing` rezervinde `ref_id`, `usage` kaydında `ref_id` olarak geçer. |
| `workspace_id` | uuid | hayır | İşin ait olduğu çalışma alanı. FK değildir. Ücretsiz denemede görsel olmadığı için hep doludur. |
| `user_id` | uuid | hayır | İsteyen kullanıcı. FK değildir. |
| `message_id` | uuid | hayır | `chat`'teki cevap (`assistant`) mesajı. FK değildir. |
| `model_id` | uuid | hayır | Kullanılan model. FK değildir. |
| `kind` | text | hayır | `image` ya da `video`. |
| `gateway` | text | hayır | İsteğin gittiği yol (`fal` ya da `litellm`), iş açılırken katalogdan **kopya**. Hangi adapter'ın kullanılacağını belirler. |
| `gateway_model_name` | text | hayır | Geçitteki model adı ya da uç nokta, katalogdan **kopya**. Durum sorulurken aynı uç noktaya gidilir. |
| `options` | jsonb | hayır | Üretim ayarları: boyut, oran, video süresi gibi. İstek metni (prompt) buraya **yazılmaz**. |
| `reservation_id` | uuid | hayır | `billing`'den alınan rezervin kimliği. FK değildir. |
| `status` | text | hayır | `pending` (kaydedildi, sağlayıcıya gönderiliyor), `running` (sağlayıcıda), `completed`, `failed`. |
| `provider_request_id` | text | evet | Sağlayıcının verdiği iş numarası. Durum bununla sorulur. Sağlayıcıya gönderilince dolar. |
| `error_code` | text | evet | `status = failed` ise hatanın kodu, ör. `provider_error`, `timeout`. |
| `unit` | text | hayır | Ücret birimi: `image` ya da `video_second`. |
| `requested_count` | integer | hayır | İstenen miktar: görsel sayısı ya da video saniyesi. Rezerv buna göre tahmin edilir. |
| `produced_count` | integer | evet | Gerçekte üretilen miktar. İş bitince dolar. |
| `unit_price` | bigint | hayır | Birim fiyatı, iş açılırken `model` servisinden **kopya** (USD mikro-cent). |
| `cost` | bigint | evet | Gerçek maliyet = `unit_price × produced_count`. İş bitince dolar. Hata veren işte sağlayıcı ücret aldıysa o tutar, almadıysa 0 (`media.failed` olayıyla aynı). |
| `created_at` | timestamptz | hayır | İşin açıldığı zaman. |
| `submitted_at` | timestamptz | evet | Sağlayıcıya gönderildiği zaman. |
| `last_checked_at` | timestamptz | evet | Sağlayıcıya en son "bitti mi?" diye sorulduğu zaman. |
| `finished_at` | timestamptz | evet | İşin bittiği ya da hata verdiği zaman. |

Kurallar:

- `message_id` benzersizdir (UNIQUE). Bir cevap mesajı için tek iş olur; aynı istek iki kez gelse bile iki kez üretilmez.
- `kind`, `gateway`, `unit`, `status` yalnızca yukarıdaki değerlerden biri olabilir (CHECK).
- `requested_count > 0`, `produced_count >= 0`, `unit_price >= 0`, `cost >= 0` (CHECK).
- `status = running` ise `provider_request_id` ve `submitted_at` dolu olmalıdır (CHECK).
- `status` `completed` ya da `failed` ise `finished_at` ve `cost` dolu olmalıdır (CHECK).
- `status = failed` ise `error_code` dolu olmalıdır (CHECK).
- Durum yalnızca ileri gider: `pending` → `running` → `completed` ya da `failed`. Biten iş tekrar açılmaz.

### `tbl_media_files` — üretilen dosyalar

Her üretilen dosya için bir satır. Dosyanın kendisi MinIO'da durur; burada adresi ve bilgileri tutulur.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. `media.completed` olayıyla `chat`'e gider. |
| `job_id` | uuid | hayır | Dosyayı üreten iş. FK → `tbl_media_jobs.id`. |
| `workspace_id` | uuid | hayır | Dosyanın sahibi olan çalışma alanı. Erişim kontrolü için işten kopyalanır. |
| `object_key` | text | hayır | MinIO'daki adres, ör. `w-A/j-1/1.png`. |
| `content_type` | text | hayır | Dosya türü, ör. `image/png`, `video/mp4`. |
| `size_bytes` | bigint | hayır | Dosya boyutu. |
| `width` | integer | evet | Genişlik (piksel). |
| `height` | integer | evet | Yükseklik (piksel). |
| `duration_ms` | integer | evet | Video süresi. Görselde boştur. |
| `created_at` | timestamptz | hayır | Kaydedildiği zaman. |
| `deleted_at` | timestamptz | evet | Silindiği zaman (soft delete). Boşsa silinmemiştir. |

Kurallar:

- `object_key` benzersizdir (UNIQUE).
- `size_bytes > 0` (CHECK).

Dosya tarayıcıya doğrudan MinIO adresiyle verilmez. Tarayıcı dosyayı `media-jobs`'tan ister; servis kullanıcının o çalışma alanına üye olduğunu kontrol eder ve birkaç dakika geçerli **imzalı bir bağlantı** döner. İmzalı bağlantı, süresi dolunca çalışmayan, tek dosyaya özel bir adrestir; başkasına iletilse bile kısa sürede geçersiz olur.

### `tbl_outbox` — giden olaylar

Sütunları `chat` servisindekiyle aynıdır, bkz. [chat şeması](../chat/SCHEMA.md). `media-jobs` şu olayları yayınlar: `media.completed`, `media.failed`.

`media-jobs` `user.deleted` olayını dinler ve işledikten sonra `tbl_processed_events` tablosuna yazar (sütunları `chat`'tekiyle aynı). İşler `chat`'ten HTTP ile gelir.

## Index'ler

| Index | Hangi soru için |
| --- | --- |
| `tbl_media_jobs (message_id)` (UNIQUE kuralı bunu zaten sağlar) | "Bu mesaj için iş açıldı mı?" |
| `tbl_media_jobs (status, last_checked_at)`, yalnızca `status = running` olanlar | "Durumu sorulacak işler hangileri?" (takip görevi) |
| `tbl_media_jobs (workspace_id, created_at DESC)` | "Bu çalışma alanının ürettikleri" |
| `tbl_media_files (job_id)` | "Bu işin dosyaları" |
| `tbl_outbox (next_attempt_at)`, yalnızca `published_at IS NULL` olanlar | "Gönderilme sırası gelmiş olaylar hangileri?" |

## Akışlar

### İş açma (chat → media-jobs, HTTP)

1. `chat`, cevap mesajını `pending` durumunda açar ve `media-jobs`'a mesaj kimliği, model, istek metni ve ayarlarla iş ister.
2. `media-jobs`, `model` servisinden modelin geçit bilgisini ve güncel birim fiyatını alır. Model `active` ve `kind` uygun değilse reddeder.
3. `billing`'den rezerv ister (`source = media`, `ref_id` = iş kimliği, tahmini maliyet = birim fiyat × `requested_count`, USD mikro-cent; krediye `billing` çevirir). `billing` plan iznini ve krediyi kontrol eder. Reddedilirse iş açılmaz, neden `chat`'e döner ("planınız görsel içermiyor" ya da "krediniz yetmiyor").
4. İş `pending` olarak kaydedilir, istek sağlayıcıya gönderilir. Sağlayıcı iş numarasını verince `running` olur, `provider_request_id` ve `submitted_at` dolar.
5. Sağlayıcıya gönderme başarısız olursa iş `failed` olur ve `media.failed` yayınlanır.

İstek metni yalnızca 4. adımda sağlayıcıya iletilir ve hiçbir tabloya yazılmaz.

### Takip

1. Bir arka plan görevi birkaç saniyede bir `running` işlerin durumunu sağlayıcıya sorar ve `last_checked_at` sütununu günceller.
2. İş bittiyse dosyalar sağlayıcıdan indirilip MinIO'ya yüklenir.
3. Tek bir transaction içinde: `tbl_media_files` satırları eklenir, iş `completed` olur, `produced_count`, `cost` ve `finished_at` dolar, `media.completed` olayı `tbl_outbox` tablosuna yazılır.
4. Sağlayıcı hata verdiyse ya da iş süre sınırını aştıysa iş `failed` olur, `cost` sağlayıcının kestiği tutardır (kesmediyse 0), `media.failed` yayınlanır.

### Olaylardan sonra

- `chat`: `media.completed` ile mesajı `completed` yapar (mesaj işe `media_job_id` ile bağlıdır; dosyalar `media-jobs`'tan iş kimliğiyle okunur); `media.failed` ile mesajı `failed` yapar.
- `billing`: rezervi kesinleştirir ya da iptal eder.
- `usage`: ham kullanım kaydını yazar.

## Verilen kararlar

- Görsel ve video isteği sohbetin içinde yapılır; iş bir `chat` cevap mesajına bağlıdır.
- İstek metni yalnızca `chat`'te (şifreli) durur; `media-jobs` saklamaz.
- Sağlayıcı adapter'ları bu servistedir. Geçit bilgisi ve birim fiyatı iş açılırken kopyalanır.
- Plan izni ve kredi `billing` rezerviyle kontrol edilir.
- Dosyalar MinIO'da durur, tarayıcıya yalnızca kısa süreli imzalı bağlantıyla verilir.
- İşin süre sınırı görselde 5 dakika, videoda 20 dakikadır. Aşan iş `failed` (`timeout`) olur, kredi düşmez. `media-jobs` rezerv isterken bu süre sınırını `billing`'e bildirir; rezervin süresi buna göre belirlenir.
- Başlangıçta durum ara ara sorulur (takip görevi). Sağlayıcının haber vermesi (webhook) gerekirse sonra eklenir.

## Açık sorular

- fal.ai API key'i nerede duracak? Mimari kural "sağlayıcı key'leri yalnızca LiteLLM'de" diyor. fal.ai LiteLLM üzerinden çağrılabiliyorsa key orada kalır; çağrılamıyorsa kurala bir istisna için ADR gerekir. Faz 8 (görsel üretimi) öncesi karar verilecek.
- Video için hangi süreler sunulacak (ör. 5 ve 10 saniye)?
- Kullanıcı tek bir sohbeti silince bu servisteki dosyalar nasıl silinecek? `chat` bunun için bir olay yayınlamıyor. (Hesap silme `user.deleted` olayıyla çözüldü; bu servis olayı dinleyip çalışma alanının dosyalarını siler.)
- Dosyalar ne kadar süre saklanacak? MinIO depolama maliyeti var.
- Gönderilmiş `tbl_outbox` kayıtları 7 gün sonra silinecek (bkz. [chat şeması](../chat/SCHEMA.md#temizlik)). Bu servisin worker'ı henüz yok, yazılınca temizlik adımını da ekleyeceğim.
