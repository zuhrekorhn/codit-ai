# chat servisi — veritabanı şeması

Durum: taslak v1 (Faz 1). Veritabanı: PostgreSQL, yalnızca `chat` servisine ait (`chat_db`).

Bu belge `chat` servisinin veritabanında hangi tabloların olduğunu, sütunlarını ve tabloların birbirine nasıl bağlandığını anlatır. Başka hiçbir servis bu tablolara erişmez.

## Genel çizim

```mermaid
erDiagram
    tbl_conversations ||--o{ tbl_messages : "içerir"
    tbl_messages ||--|| tbl_message_contents : "içeriği"

    tbl_conversations {
        uuid id PK
        uuid workspace_id "NULL: anonim sohbet"
        uuid trial_session_id "NULL: üye sohbeti"
        uuid created_by "NULL: anonim sohbet"
        bytea title_encrypted "NULL: başlık henüz yok"
        text title_key_id
        text selection_mode "auto ya da manual"
        uuid selected_model_id "NULL: auto"
        timestamptz created_at
        timestamptz updated_at
        timestamptz deleted_at "NULL: silinmemiş"
    }
    tbl_messages {
        uuid id PK
        uuid conversation_id FK
        int seq
        int variant "yeniden üretme sürümü, varsayılan 1"
        text role
        text status
        text error_code
        text finish_reason "NULL: bitmemiş ya da kullanıcı mesajı"
        uuid model_id
        int input_tokens
        int output_tokens
        uuid reservation_id
        uuid media_job_id
        timestamptz created_at
        timestamptz completed_at
    }
    tbl_message_contents {
        uuid message_id PK, FK
        bytea body_encrypted
        text key_id
    }
    tbl_outbox {
        uuid id PK "event_id"
        text event_type
        jsonb payload
        text trace_id
        timestamptz created_at
        timestamptz published_at "NULL: henüz gönderilmedi"
    }
    tbl_processed_events {
        uuid event_id PK
        text event_type
        timestamptz processed_at
    }
```

`tbl_outbox` ve `tbl_processed_events` iş tablosu değil, altyapı tablosudur. Diğer tablolara bağlı değildirler.

## Tablolar

### `tbl_conversations` — sohbetler

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `workspace_id` | uuid | evet | Sohbetin sahibi olan çalışma alanı. `account` servisinin verisi olduğu için FK değildir. Anonim sohbette boştur. |
| `trial_session_id` | uuid | evet | Üye olmayan ziyaretçinin geçici oturum kimliği. Üye sohbetinde boştur. |
| `created_by` | uuid | evet | Sohbeti başlatan kullanıcı. Anonim sohbette boştur. |
| `title_encrypted` | bytea | evet | Sohbet başlığı, şifreli. İlk cevaptan sonra üretilene kadar boştur. |
| `title_key_id` | text | evet | Başlığın hangi anahtarla şifrelendiği. Başlık varsa doludur. |
| `selection_mode` | text | hayır | Kullanıcının tercihi: `auto` (router seçer) ya da `manual` (kullanıcı seçti). Varsayılan `auto`. |
| `selected_model_id` | uuid | evet | `manual` ise kullanıcının seçtiği model. `auto` ise boş. `model` servisinin verisi, FK değildir. |
| `created_at` | timestamptz | hayır | Oluşturulma zamanı. |
| `updated_at` | timestamptz | hayır | Son etkinlik zamanı. Sohbet listesi buna göre sıralanır. |
| `deleted_at` | timestamptz | evet | Kullanıcı sildiğinde dolar (soft delete). Boşsa sohbet silinmemiştir. |

Kurallar:

- `workspace_id` ya da `trial_session_id` sütunlarından en az biri dolu olmalıdır (CHECK). Sahipsiz sohbet olmaz.
- `selection_mode` yalnızca `auto` ya da `manual` olabilir; `manual` ise `selected_model_id` dolu, `auto` ise boştur (CHECK). Ücretsiz denemede tercih ne olursa olsun deneme kuralı uygulanır (olayda `selection_mode = trial`).
- `title_encrypted` doluysa `title_key_id` de dolu olmalıdır (CHECK).

### `tbl_messages` — mesajlar

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `conversation_id` | uuid | hayır | Mesajın ait olduğu sohbet. FK → `tbl_conversations.id`. |
| `seq` | integer | hayır | Sohbet içindeki sıra numarası (1, 2, 3...). |
| `variant` | integer | hayır | Aynı sıradaki cevabın sürümü. İlk cevap `1`; kullanıcı "yeniden üret" dedikçe aynı `seq` ile `2`, `3`… eklenir. Kullanıcı mesajında hep `1`. Varsayılan `1`. |
| `role` | text | hayır | Mesajı kim yazdı: `user` (insan) ya da `assistant` (model). |
| `status` | text | hayır | `pending`, `streaming`, `completed`, `failed`, `cancelled`. |
| `error_code` | text | evet | `status = failed` ise hatanın kodu. |
| `finish_reason` | text | evet | Cevap neden bitti: `stop` (normal), `length` (uzunluk sınırı, arayüz "devam et" gösterebilir), `cancelled` (kullanıcı durdurdu), `content_filter` (sağlayıcı içerik filtresi). Yalnızca biten `assistant` mesajında doludur. |
| `model_id` | uuid | evet | Cevabı üreten model. `model` servisinin verisi, FK değildir. Yalnızca `assistant` mesajında doludur. |
| `input_tokens` | integer | evet | Modele giden token sayısı. Yalnızca `assistant` mesajında, cevap bitince dolar. |
| `output_tokens` | integer | evet | Modelden gelen token sayısı. Yalnızca `assistant` mesajında, cevap bitince dolar. |
| `reservation_id` | uuid | evet | `billing` servisinden alınan kredi rezervinin kimliği. Yalnızca `assistant` mesajında doludur. Anonim deneme mesajında boştur (kredi değil deneme hakkı düşer). Görsel ve video cevabında da boştur; o rezervi `media-jobs` alır. |
| `media_job_id` | uuid | evet | Cevap bir görsel ya da video ise `media-jobs` servisindeki işin kimliği. Dosyalar bu kimlikle `media-jobs`'tan istenir. FK değildir. Metin cevabında boştur. |
| `created_at` | timestamptz | hayır | Oluşturulma zamanı. |
| `completed_at` | timestamptz | evet | Cevabın bittiği ya da hata verdiği zaman. Süre ölçümü için. |

Kurallar:

- `(conversation_id, seq, variant)` benzersizdir (UNIQUE). Aynı sırada birden çok sürüm olabilir, ama aynı sürüm iki kez olamaz.
- `role = user` ise `variant = 1`'dir (CHECK). Yeniden üretme yalnızca cevaplar içindir.
- Bir sıradaki güncel cevap, en büyük `variant`'tır. Ayrıca "güncel mi" sütunu tutulmaz (hesaplanabilen veri saklanmaz). Modele gönderilen sohbet geçmişi her sıranın güncel sürümünden oluşur.
- Her sürüm ayrı bir mesajdır: kendi `id`'si, rezervi ve `message.completed` olayı vardır. Yeniden üretilen her cevap ayrıca ücretlendirilir.
- `finish_reason` yalnızca yukarıdaki dört değerden biri olabilir (CHECK).
- `role` yalnızca `user` ya da `assistant` olabilir (CHECK).
- `status` yalnızca yukarıdaki beş değerden biri olabilir (CHECK).
- Token sayıları 0 ya da pozitiftir (CHECK).
- Kullanıcı cevabı durdurursa mesaj `cancelled` olur, o ana kadar gelen kısım saklanır ve gösterilir. Durdurma hata değildir: `message.completed` olayı `finish_reason = cancelled` ile yayınlanır, üretilen kısım ücretlendirilir (karar 2026-12-09).
- Bizim taraftaki hata (sağlayıcı hatası, zaman aşımı, kopan bağlantı) mesajı `failed` yapar ve `message.failed` yayınlanır. Kullanıcıdan kredi alınmaz.
- Cevaptan önce sıra: `model`'den tahmini maliyet ve seçim alınır → bu tutarla `billing`'den rezerv istenir → cevap `model`'den istenir. `chat` tutarı olduğu gibi iletir; kredi birimini ve model fiyatlarını bilmez (karar 2026-12-09).
- Bir cevabın süre sınırı 5 dakikadır; aşan cevap `failed` (`timeout`) olur. `chat` rezerv isterken bu süre sınırını `billing`'e bildirir.
- İçerik ne zaman yazılır: kullanıcı mesajının içeriği modele gitmeden önce yazılır. Cevabın içeriği akış sırasında bellekte toplanır ve cevap bittiğinde (`completed` ya da `cancelled`) durumla aynı transaction içinde bir kez yazılır. `chat` akış sırasında çökerse yarım metin kaybolur; kullanıcıdan kredi alınmadığı için kaybı yoktur, "Yeniden dene" ile yeni bir cevap üretir (karar 2026-12-09).
- Yarıda kalan cevaplar bir bekçi görevle kapatılır, bkz. [Akışlar](#yarıda-kalan-cevap).

Bilinçli olarak tutulmayanlar:

- Mesajın maliyeti: maliyeti `model` hesaplar ve cevabın sonunda `chat`'e döner. `chat` maliyeti ve fiyatı tabloya yazmaz, yalnızca `message.completed` olayına koyup iletir. Krediye çevirmek `billing`'in, kaydetmek `usage`'ın işidir. `chat` tabloda yalnızca token sayılarını tutar.
- Sohbetin toplam token'ı: mesajların toplamından hesaplanabilir. Ayrıca saklanırsa iki değer birbirini tutmayabilir.

### `tbl_message_contents` — mesaj içerikleri (şifreli)

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `message_id` | uuid | hayır | Birincil anahtar ve FK → `tbl_messages.id`. Her mesajın en fazla bir içeriği vardır (bire-bir). Yarıda kalıp `failed` olan cevabın içerik satırı olmayabilir. |
| `body_encrypted` | bytea | hayır | Mesajın içeriği, şifreli. Şifresi çözülünce bir parça listesidir (JSON): `[{"type": "text", "text": "…"}]`. İleride görsel parçası (`{"type": "image", "file_id": "…"}`) eklenir; dosyanın kendisi burada değil, ayrı depoda durur. |
| `key_id` | text | hayır | Hangi anahtarla şifrelendiği. Anahtar değiştirilse de (rotasyon) eski mesajlar çözülebilsin diye. |

İçerik ayrı tabloda durur. Böylece mesaj listesi, durum ve token gibi sorgular şifreli büyük veriye dokunmaz. İçerik okuma yetkisi de ayrı tutulabilir.

### `tbl_outbox` — giden olaylar

Mimari kural: olay yayınlayan servis outbox desenini kullanır. `chat`, bir mesajı kaydettiği aynı transaction içinde olayı bu tabloya yazar. Ayrı bir süreç tabloyu okuyup olayı RabbitMQ'ya gönderir ve `published_at` sütununu doldurur.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Olayın kimliği (`event_id`). Tüketiciler tekrarı bununla anlar. |
| `event_type` | text | hayır | Ör. `message.completed`, `message.failed`. |
| `payload` | jsonb | hayır | Olayın içeriği. Şeması `contracts/events/` altındadır. Mesaj metni asla buraya yazılmaz. |
| `trace_id` | text | hayır | İzleme kimliği (OpenTelemetry). |
| `created_at` | timestamptz | hayır | Olayın yazıldığı zaman. |
| `published_at` | timestamptz | evet | Kuyruğa gönderildiği zaman. Boşsa henüz gönderilmemiştir. |

### `tbl_processed_events` — işlenmiş olaylar

Mimari kural: olay tüketicileri idempotent olur. `chat`'in dinlediği olaylar (`user.registered`, `media.completed`, `media.failed`, `user.deleted`) işlendikten sonra buraya yazılır. Aynı olay tekrar gelirse yok sayılır.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `event_id` | uuid | hayır | Birincil anahtar. İşlenen olayın kimliği. |
| `event_type` | text | hayır | Olayın türü. |
| `processed_at` | timestamptz | hayır | İşlendiği zaman. |

## Index'ler

Index'ler, ekranın sık sorduğu sorular için açılır:

| Index | Hangi soru için |
| --- | --- |
| `tbl_conversations (workspace_id, updated_at DESC)`, yalnızca `deleted_at IS NULL` olanlar | "Bu çalışma alanının sohbetlerini en yeniden eskiye göster" |
| `tbl_conversations (trial_session_id)`, yalnızca `trial_session_id IS NOT NULL` olanlar | "Bu ziyaretçinin sohbeti hangisi?" ve üyelik sonrası bağlama |
| `tbl_messages (conversation_id, seq)` (UNIQUE kuralı bunu zaten sağlar) | "Bu sohbetin mesajlarını sırayla getir" |
| `tbl_messages (created_at)`, yalnızca `status IN ('pending', 'streaming')` olanlar | "Süresi geçtiği hâlde hâlâ yazılıyor görünen mesaj var mı?" (bekçi görev). Bu durumdaki mesaj az olduğu için index küçük kalır. |
| `tbl_outbox (created_at)`, yalnızca `published_at IS NULL` olanlar | "Gönderilmeyi bekleyen olaylar hangileri?" |

## Akışlar

### Anonim sohbetin hesaba bağlanması

1. Üye olmayan ziyaretçinin sohbeti `trial_session_id` ile kaydedilir. `workspace_id` ve `created_by` boştur.
2. Ziyaretçi üye olunca `account` servisi `user.registered` olayını yayınlar (içinde yeni `workspace_id`, kullanıcı kimliği ve eski `trial_session_id`).
3. `chat` olayı dinler ve `tbl_processed_events` tablosuna bakar. Olay daha önce işlenmişse durur.
4. `trial_session_id` eşleşen ve henüz bağlanmamış (`workspace_id IS NULL`) sohbetlere `workspace_id` ve `created_by` yazılır. Olay `tbl_processed_events` tablosuna eklenir. İki işlem aynı transaction içindedir.

Olay birkaç milisaniye ile birkaç saniye arasında gecikebilir. Kullanıcı üye olur olmaz bekleyen mesajını gönderirse mesaj, sohbet bağlanmadan `chat`'e ulaşabilir ve `404` alır. Bunu önlemek için arayüz üyelik biter bitmez, mesajı göndermeden önce sohbeti senkron olarak **sahiplenir**:

5. Arayüz `chat`'in sahiplenme ucunu çağırır. İstek hem yeni kullanıcı token'ını (`uid`, `wids`) hem misafir token'ını (`trial_session_id`) taşır. `chat` iki imzayı da doğrular, sonra `account`'a deneme oturumunun bu kullanıcıya bağlandığını sorar (`GET /internal/trial-sessions/{id}`, `user_id == uid`). Üçü birden tutmadan sahiplenme yapılmaz; böylece başkasının misafir token'ını ele geçiren biri o sohbeti kendi hesabına alamaz.
6. `chat` 4. adımdaki yazmayı yapar ve döner. Mesaj ondan sonra gönderilir.
7. Olay sonra gelirse 4. adım bir şey değiştirmez (yalnızca `workspace_id IS NULL` olan sohbetler güncellenir) ve olay işlenmiş olarak kaydedilir. Kullanıcı sahiplenmeden önce sekmeyi kapatırsa sohbeti olay bağlar.

Uç ayrıntısı chat OpenAPI'sindedir (#12) (karar 2026-12-09).

### Yarıda kalan cevap

`chat` cevap akarken çökerse (sunucu yeniden başladı, süreç öldü) mesaj `pending` ya da `streaming` durumunda kalır ve olay yayınlanmaz. Kredi rezervi açık, kullanım kaydı yok, kullanıcı dönen bir simge görür. Bunu bir bekçi görev kapatır:

1. `chat` içinde dakikada bir çalışır (outbox gönderici gibi ayrı bir süreç).
2. Süre sınırı + 2 dakika (bugün 7 dakika) önce oluşturulmuş ve hâlâ `pending` ya da `streaming` olan `assistant` mesajlarını bulur.
3. Her biri için tek bir transaction içinde: mesaj `failed` olur, `error_code = interrupted`, `completed_at` dolar; `message.failed` olayı `tbl_outbox`'a yazılır. Token sayıları bilinmediği için boş, `cost` 0'dır; `usage_estimated = true`. Sağlayıcıya ödenen gerçek tutar LiteLLM kayıtlarında görülür.
4. Durum değişikliği koşulludur: yalnızca durum hâlâ `pending` ya da `streaming` ise yapılır. Aynı anda cevap gerçekten biterse ya da bekçinin iki kopyası çalışırsa, ilk davranan kazanır, diğeri hiçbir şey yapmaz. Böylece aynı mesaj için iki olay çıkmaz.

Sonuç: `billing` rezervi iptal eder (kredi kesilmez), `usage` başarısız kaydı yazar, arayüz "Cevap yarıda kaldı" ve "Yeniden dene" gösterir. 2 dakikalık pay, rezervin süresinden (süre sınırı + 10 dakika) kısa olduğu için rezerv kendi kendine dolmadan iptal edilir.

### Silme

- Kullanıcı sohbeti silince `deleted_at` doldurulur, sohbet ekranda görünmez.
- Belirli bir süre sonra bir temizlik görevi sohbeti, mesajlarını ve içeriklerini kalıcı olarak siler (KVKK).
- Hiç üye olmamış ziyaretçilerin anonim sohbetleri de belirli bir süre sonra kalıcı olarak silinir. Temizlik görevi bunları `workspace_id IS NULL` ile seçer: hesaba bağlanmış sohbette `trial_session_id` dolu kaldığı için o sütuna bakmak, bağlanmış sohbeti de silerdi.

## Verilen kararlar

- Mesaj içeriği baştan bir parça listesidir (Claude, GPT ve Gemini API'lerindeki biçim). İlk sürümde yalnızca `text` parçası kabul edilir; başka tür gelirse `422` döner: üst kod `validation_failed`, ilgili parça `errors[]` içinde `code: unsupported_content_type` ile gösterilir. Görsel girişi (Faz 8) yeni bir parça türü olarak eklenir; API ve kayıtlı mesajlar değişmez (karar 2026-12-09).
- Metin olduğu gibi saklanır. Arayüz model cevabını Markdown olarak (güvenli biçimde, XSS'e karşı temizlenmiş) gösterir; kullanıcının mesajı düz metin gösterilir.
- Bir kullanıcı mesajı en fazla 100.000 karakterdir: bütün metin parçalarının toplamı (öneri, değiştirilebilir). Bir mesajda en fazla 20 parça olur (öneri). Boş ya da yalnızca boşluktan oluşan metin reddedilir (`422`, `code: empty`). Aşan sınırlar da `422` ile döner (`code: too_long`, `too_many_parts`). Asıl sınır modelin bağlam penceresidir: `model` sohbet geçmişini bu pencereye göre kırpar (Faz 3).
- Modelin ürettiği görsel ve videolar parça listesine yazılmaz, `media_job_id` ile `media-jobs`'tan alınır. API cevabında arayüze yine bir parça olarak sunulabilir; biçimi chat OpenAPI'sinde (#12) belirlenir.

- İçerik şifrelidir, sayılar ve durumlar şifresizdir. Mesaj metni ve sohbet başlığı şifreli tutulur.
- Arama, başlangıçta servis içinde çözülerek yapılır (yalnızca o çalışma alanının verisi). Arama yavaşlarsa ayrı bir arama indeksi bir ADR ile değerlendirilir.
- Başka servislerin kimlikleri (`workspace_id`, `created_by`, `model_id`, `reservation_id`, `media_job_id`) sütun olarak tutulur ama FK değildir. Her servisin veritabanı ayrıdır.
- Silme önce yumuşak silmedir (`deleted_at`), sonra kalıcı silme gelir.
- Çökmede yarım kalan cevabın metni saklanmaz; mesaj bekçi görevle `failed` (`interrupted`) olur, maliyet 0 ve tahmini olarak kaydedilir (karar 2026-12-09).

## Açık sorular

- Silinen sohbetler kaç gün sonra kalıcı olarak silinecek? (Öneri: 30 gün. KVKK danışmanıyla netleşecek.)
- Hiç üye olmamış ziyaretçinin anonim sohbeti kaç gün tutulacak? (Öneri: 7 gün.)
- Şifreleme anahtarları nerede tutulacak ve nasıl değiştirilecek (anahtar yönetimi)? Faz 2'de karar verilecek.
- `tbl_processed_events` ve gönderilmiş `tbl_outbox` kayıtları ne kadar süre saklanacak?
