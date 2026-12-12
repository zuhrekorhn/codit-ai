# billing servisi — veritabanı şeması

Durum: taslak v1 (Faz 1). Veritabanı: PostgreSQL, yalnızca `billing` servisine ait (`billing_db`).

Bu belge `billing` servisinin tablolarını anlatır: kredi girişleri, kredi hareketleri ve rezervler; planlar, paketler ve abonelikler. Ödeme ve fatura tabloları, sanal POS ve e-Arşiv bilgileri netleşince eklenecek. Başka hiçbir servis bu tablolara erişmez.

## Temel fikir

- Kredi tek bir "bakiye" sayısı olarak tutulmaz (ADR 0005).
- Hesaba kredi **girdiğinde** `tbl_credit_grants` tablosuna bir satır eklenir (+).
- Kredi **düştüğünde** `tbl_credit_transactions` tablosuna bir satır eklenir (−).
- Bu iki tablodaki satırlar hiçbir zaman silinmez ve değiştirilmez. Düzeltme gerekirse yeni bir satır eklenir.
- Mesajdan önce tahmini kredi `tbl_credit_reservations` tablosunda kenara ayrılır. Rezerv bir kredi hareketi değildir, geçici bir takip kaydıdır. Bu yüzden durumu değişebilir.

Örnek: Ayşe'nin hesabına 1 Aralık'ta abonelikten 1000 kredi girer (ay sonunda biter), 3 Aralık'ta 500'lük paket alır (3 Aralık 2027'ye kadar geçerli; paket süresi henüz kesinleşmedi, bkz. açık sorular). 5 Aralık'ta bir mesaj 32 kredi tutar ve abonelik kredisinden düşer. 31 Aralık'ta abonelik kredisinin kalan 968'i "süresi doldu" satırıyla düşer. Ayşe'nin elinde paketten gelen 500 kredi kalır.

## Genel çizim

```mermaid
erDiagram
    tbl_plans ||--o{ tbl_subscriptions : "satın alınır"
    tbl_subscriptions ||--o{ tbl_subscription_periods : "her ay"
    tbl_subscription_periods ||--|| tbl_credit_grants : "source_ref"
    tbl_credit_grants ||--o{ tbl_credit_transactions : "düşülür"
    tbl_credit_reservations ||--o{ tbl_credit_transactions : "kesinleşince"

    tbl_plans {
        uuid id PK
        text code
        text name
        bigint price_usd_cents
        bigint monthly_credits
        text_array features
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }
    tbl_credit_packs {
        uuid id PK
        text code
        text name
        bigint price_usd_cents
        bigint credits
        int validity_days "NULL: süresiz"
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }
    tbl_subscriptions {
        uuid id PK
        uuid workspace_id
        uuid plan_id FK
        text status
        timestamptz started_at
        timestamptz canceled_at "NULL: iptal edilmedi"
        timestamptz ended_at "NULL: bitmedi"
    }
    tbl_subscription_periods {
        uuid id PK
        uuid subscription_id FK
        timestamptz period_start
        timestamptz period_end
        bigint price_usd_cents "kopya"
        bigint credits "kopya"
        text_array features "kopya"
        timestamptz created_at
    }

    tbl_credit_grants {
        uuid id PK
        uuid workspace_id
        text source
        uuid source_ref "NULL: düzeltme"
        bigint amount
        text note "NULL: açıklama yok"
        timestamptz granted_at
        timestamptz expires_at "NULL: süresiz"
    }
    tbl_credit_transactions {
        uuid id PK
        uuid workspace_id
        uuid grant_id FK
        text type
        bigint amount
        uuid reservation_id FK "NULL: harcama değil"
        text note "NULL: açıklama yok"
        timestamptz created_at
    }
    tbl_credit_reservations {
        uuid id PK
        uuid workspace_id
        text source
        uuid ref_id
        bigint estimated_amount
        bigint actual_amount "NULL: henüz kesinleşmedi"
        text status
        timestamptz created_at
        timestamptz expires_at
        timestamptz closed_at "NULL: hâlâ açık"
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
    tbl_processed_events {
        uuid event_id PK
        text event_type
        timestamptz processed_at
    }
```

`tbl_outbox` ve `tbl_processed_events` iş tablosu değil, altyapı tablosudur. Diğer tablolara bağlı değildirler. `tbl_credit_packs` şimdilik başka bir tabloya bağlı değildir; paket satın alma kaydı ödeme tablolarıyla birlikte eklenecek. `source_ref` bağlantısı FK değildir (bkz. verilen kararlar).

## Tablolar

### `tbl_credit_grants` — kredi girişleri (tahsisler)

Hesaba kredi her girdiğinde bir satır. Telefon hattındaki "kalan paketlerim" listesi gibi: her paketin kendi miktarı ve bitiş tarihi vardır.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `workspace_id` | uuid | hayır | Kredinin sahibi olan çalışma alanı. `account` servisinin verisi olduğu için FK değildir. |
| `source` | text | hayır | Kredi nereden geldi: `subscription` (abonelik), `pack` (ek paket), `trial` (deneme), `adjustment` (düzeltme). |
| `source_ref` | uuid | evet | Krediyi doğuran kaydın kimliği (ör. abonelik dönemi ya da ödeme). İlgili tablolar 2. bölümde gelecek. `adjustment` satırında boştur. |
| `amount` | bigint | hayır | Giren kredi miktarı. Her zaman pozitiftir. Sonradan değişmez. |
| `note` | text | evet | Açıklama. `adjustment` satırında neden verildiği yazılır. |
| `granted_at` | timestamptz | hayır | Kredinin hesaba girdiği zaman. |
| `expires_at` | timestamptz | evet | Kredinin geçersiz olacağı zaman. Abonelik kredisinde dönem sonudur. Boşsa süresizdir. |

Kurallar:

- `amount > 0` (CHECK).
- `source` yalnızca yukarıdaki dört değerden biri olabilir (CHECK).
- `source` `adjustment` değilse `source_ref` dolu olmalıdır (CHECK).
- `(source, source_ref)` benzersizdir (UNIQUE). Aynı ödeme ya da aynı abonelik dönemi için iki kez kredi verilemez.
- `expires_at` doluysa `granted_at`'ten sonra olmalıdır (CHECK).

Bilinçli olarak tutulmayanlar:

- Kalan kredi: `amount` + o tahsise ait hareketlerin toplamıdır, istendiğinde hesaplanır. Ayrı bir sütunda tutulursa iki değer birbirini tutmayabilir.

### `tbl_credit_transactions` — kredi hareketleri (defter)

Kredi her düştüğünde bir satır. Banka dökümü gibi okunur. Her satır hangi tahsisten düştüğünü gösterir.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `workspace_id` | uuid | hayır | Çalışma alanı. Tahsisteki ile aynıdır, sorguları kolaylaştırmak için burada da tutulur. |
| `grant_id` | uuid | hayır | Kredinin düştüğü tahsis. FK → `tbl_credit_grants.id`. |
| `type` | text | hayır | `spend` (mesaj harcaması), `expire` (süresi doldu), `adjustment` (düzeltme). |
| `amount` | bigint | hayır | Düşen kredi. Her zaman negatiftir (ör. `-32`). |
| `reservation_id` | uuid | evet | Harcamanın ait olduğu rezerv. FK → `tbl_credit_reservations.id`. Yalnızca `spend` satırında doludur. |
| `note` | text | evet | Açıklama. `adjustment` satırında nedeni yazılır. |
| `created_at` | timestamptz | hayır | Hareketin zamanı. |

Kurallar:

- `amount < 0` (CHECK). Kredi eklemek bu tablonun işi değildir: geri verilecek kredi `tbl_credit_grants` tablosuna `adjustment` olarak yeni bir satırla girer.
- `type` yalnızca yukarıdaki üç değerden biri olabilir (CHECK).
- `type = spend` ise `reservation_id` dolu, değilse boş olmalıdır (CHECK).
- Bir tahsis için en fazla bir `expire` satırı olabilir (koşullu UNIQUE: `grant_id`, yalnızca `type = expire` olanlar).
- Bir tahsisin kalan kredisi sıfırın altına düşemez. Bu kural birden çok satıra baktığı için CHECK ile yazılamaz. Uygulama, harcamadan önce tahsis satırlarını kilitler (`SELECT ... FOR UPDATE`) ve kalanı kontrol eder.

Bir harcama iki tahsise bölünürse iki satır yazılır. Örnek: A tahsisinde 20, B'de 500 kredi var, mesaj 32 tutuyor. `A: -20` ve `B: -12` diye aynı `reservation_id` ile iki satır eklenir.

### `tbl_credit_reservations` — kredi rezervleri

Mesaj modele gitmeden önce tahmini kredi burada kenara ayrılır. Kartta otel provizyonu gibi çalışır: kredi henüz düşmemiştir ama başka bir mesaj kullanamaz.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. `chat` bu kimliği `tbl_messages.reservation_id` sütununda, `media-jobs` kendi iş kaydında saklar. |
| `workspace_id` | uuid | hayır | Çalışma alanı. |
| `source` | text | hayır | Rezervi isteyen: `chat` (sohbet cevabı) ya da `media` (görsel, video işi). |
| `ref_id` | uuid | hayır | Rezervin ait olduğu şey: `chat` için `assistant` mesajının kimliği, `media` için iş kimliği. Başka servisin verisi, FK değildir. |
| `estimated_amount` | bigint | hayır | Kenara ayrılan tahmini kredi. |
| `actual_amount` | bigint | evet | Cevap bitince hesaplanan gerçek kredi. Yalnızca `settled` durumunda doludur. |
| `status` | text | hayır | `open` (açık), `settled` (kesinleşti), `cancelled` (iptal), `expired` (süresi doldu). |
| `created_at` | timestamptz | hayır | Rezervin açıldığı zaman. |
| `expires_at` | timestamptz | hayır | Bu zamana kadar haber gelmezse rezerv kendiliğinden düşer. Rezervi isteyen servisin bildirdiği süre sınırı + 10 dakika güvenlik payı (ör. sohbet 5 + 10 = 15 dk, video 20 + 10 = 30 dk). |
| `closed_at` | timestamptz | evet | Rezervin kapandığı (kesinleştiği, iptal edildiği ya da süresinin dolduğu) zaman. Açıkken boştur. |

Kurallar:

- `(source, ref_id)` benzersizdir (UNIQUE). Bir mesaj ya da iş için tek rezerv olur. Aynı olay iki kez gelse bile ikinci kez kredi düşmez.
- `estimated_amount > 0`, `actual_amount >= 0` (CHECK).
- `source` yalnızca `chat` ya da `media`, `status` yalnızca yukarıdaki dört değerden biri olabilir (CHECK).
- `status = settled` ise `actual_amount` dolu, değilse boş olmalıdır (CHECK).
- `status = open` ise `closed_at` boş, değilse dolu olmalıdır (CHECK).
- Durum yalnızca `open` iken değişebilir. Tek istisna: süresi dolmuş (`expired`) bir rezerv için geç gelen "tamamlandı" haberi rezervi `settled` yapar (bkz. Kesinleştirme). Kapanmış rezerv tekrar `open` olmaz.

### `tbl_outbox` ve `tbl_processed_events`

Sütunları `chat` servisindekiyle aynıdır, bkz. [chat şeması](../chat/SCHEMA.md). `billing` şimdilik olay yayınlamaz; `credit.settled` ve `payment.succeeded` planlanmıştır ama dinleyenleri yoktur (bkz. `contracts/events/README.md`). Ödeme geldiğinde kredi aynı transaction içinde verilir, kendine olay göndermez. Dinlediği `message.completed`, `message.failed`, `media.completed`, `media.failed` ve `user.deleted` olaylarını işledikten sonra `tbl_processed_events` tablosuna yazar.

## Bakiye nasıl hesaplanır

- **Bir tahsisin kalanı** = tahsisin `amount` değeri + o tahsise ait hareketlerin toplamı (hareketler negatif olduğu için toplam düşer).
- **Kredi (defter bakiyesi)** = süresi geçmemiş tahsislerin kalanlarının toplamı.
- **Kullanılabilir kredi** = kredi − açık ve `expires_at` zamanı geçmemiş rezervlerin `estimated_amount` toplamı.

Yeni bir mesaj kullanılabilir krediye göre kabul edilir ya da reddedilir. Süresi geçmiş tahsis ve rezervler, durumlarını güncelleyen gece işini beklemeden hesap dışında kalır.

## Index'ler

| Index | Hangi soru için |
| --- | --- |
| `tbl_credit_grants (workspace_id, expires_at)` | "Bu çalışma alanının kredileri hangileri, önce hangisi bitiyor?" |
| `tbl_credit_grants (source, source_ref)` (UNIQUE kuralı bunu zaten sağlar) | "Bu ödeme için kredi verildi mi?" |
| `tbl_credit_transactions (grant_id)` | "Bu tahsisten ne kadar düştü?" |
| `tbl_credit_transactions (workspace_id, created_at DESC)` | "Kredi hareketlerimi en yeniden eskiye göster" |
| `tbl_credit_reservations (workspace_id)`, yalnızca `status = open` olanlar | "Bu çalışma alanının açık rezervleri ne kadar?" |
| `tbl_credit_reservations (expires_at)`, yalnızca `status = open` olanlar | "Süresi dolan rezervler hangileri?" (gece işi) |
| `tbl_outbox (next_attempt_at)`, yalnızca `published_at IS NULL` olanlar | "Gönderilme sırası gelmiş olaylar hangileri?" |

## Akışlar

### Rezerv açma (chat ya da media-jobs → billing, HTTP)

1. `chat` (mesaj kimliğiyle) ya da `media-jobs` (iş kimliği ve iş türüyle: `image`, `video`) rezerv ister. İstek tahmini **maliyeti** taşır (USD mikro-cent), krediyi değil: tahmini fiyatı bilen `model` yapar, isteyen servis tutarı olduğu gibi iletir. `billing` bu tutarı kredi birimine kendisi çevirir ve `estimated_amount`'a yazar. Böylece kredi birimi yalnızca bu serviste bilinir; birim değişirse başka servis etkilenmez (karar 2026-12-09). İstekte işin süre sınırını da bildirir (sohbet cevabı 5 dk, görsel 5 dk, video 20 dk). Süre sınırlarını işi yapan servis bilir; `billing` bu sayıları ayrıca tutmaz.
2. `billing` aynı çalışma alanı için aynı anda tek bir rezerv işlemi yürüsün diye çalışma alanına özel bir kilit alır. Böylece iki mesaj aynı krediyi birlikte ayıramaz.
3. İstek görsel ya da video içinse, çalışma alanının geçerli abonelik döneminin `features` listesinde bu tür yoksa rezerv açılmaz ve "planınız bu özelliği içermiyor" döner.
4. Kullanılabilir kredi yetmezse rezerv açılmaz, "kredi yetersiz" döner ve model çağrılmaz.
5. Yetiyorsa `status = open` olan bir satır eklenir (`expires_at` = şimdi + süre sınırı + 10 dk), rezerv kimliği isteyen servise döner.

### Kesinleştirme (`message.completed` ya da `media.completed` olayı)

1. `billing` olayı dinler. `tbl_processed_events` tablosunda varsa durur.
2. Rezerv `settled` ya da `cancelled` ise durur. `open` ya da `expired` ise devam eder: süresi dolduktan sonra gelen haber de kesinleştirilir, çünkü kullanıcı hizmeti almış, sağlayıcıya ödeme yapılmıştır (karar 2026-12-09).
3. Gerçek kredi, süresi en erken dolan tahsisten başlanarak düşülür. Gerekirse birden çok `spend` satırı yazılır.
4. Rezerv `settled` olur, `actual_amount` ve `closed_at` dolar.
5. Olay `tbl_processed_events` tablosuna yazılır. (`credit.settled` yayınlanması planlanmıştır, dinleyeni çıkınca bu adıma eklenir.)
6. 3–5. adımlar aynı transaction içindedir: ya hepsi olur ya hiçbiri.

### İptal (`message.failed` ya da `media.failed` olayı)

Rezerv `open` ise `cancelled` olur, `closed_at` dolar. Rezerv zaten `expired` ise değişmez (kredi süre dolunca serbest kalmıştı). Kredi düşülmez. Sağlayıcı bize ücret kesmiş olsa bile kullanıcıdan alınmaz; bu maliyet `usage`'da platformun kaybı olarak görünür.

Kullanıcının cevabı durdurması iptal değildir: `message.completed` (`finish_reason = cancelled`) olarak gelir ve o ana kadar üretilen kısım kadar kesinleştirilir (karar 2026-12-09).

### Gece işi

- `expires_at` zamanı geçmiş `open` rezervler `expired` olur.
- `expires_at` zamanı geçmiş ve kalanı sıfırdan büyük tahsisler için kalan miktar kadar bir `expire` satırı yazılır.

## Plan, paket ve abonelik

Plan ve paket, herkese aynı olan **menüdür**. Abonelik, bir çalışma alanının bir planı **almasıdır**. Abonelik her ay yeni bir **dönemle** yenilenir. Her dönem, o ayın fiyatını ve kredisini kopya olarak tutar. Böylece menüdeki fiyat sonradan değişse de geçmiş kayıtlar bozulmaz.

Örnek: Ayşe 1 Aralık'ta Temel plana (20 $, 1000 kredi) abone olur. Aralık dönemi açılır ve hesabına 1000 kredi girer. 1 Ocak'ta Temel planın fiyatı 25 $ olur. Ocak dönemi 25 $ ile açılır, Aralık dönemi 20 $ olarak kalır.

### `tbl_plans` — planlar (menü)

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `code` | text | hayır | Kodda kullanılan sabit ad, ör. `basic`, `pro`. Değişmez. |
| `name` | text | hayır | Ekranda görünen ad, ör. "Temel". |
| `price_usd_cents` | bigint | hayır | Aylık güncel fiyat, dolar cent olarak (20 $ = `2000`). |
| `monthly_credits` | bigint | hayır | Her dönem verilecek kredi. |
| `features` | text[] | hayır | Plana dahil ek özellikler, ör. `{image, video}`. Sohbet her planda vardır, listede yazmaz. Boş liste olabilir. |
| `is_active` | boolean | hayır | Satışta mı? Plan silinmez, `false` yapılır. Mevcut abonelikler etkilenmez. |
| `created_at` | timestamptz | hayır | Oluşturulma zamanı. |
| `updated_at` | timestamptz | hayır | Son değişiklik zamanı. |

Kurallar:

- `code` benzersizdir (UNIQUE).
- `price_usd_cents > 0`, `monthly_credits > 0` (CHECK).
- `features` yalnızca `image` ve `video` değerlerini içerebilir (CHECK).

### `tbl_credit_packs` — ek kredi paketleri (menü)

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `code` | text | hayır | Sabit ad, ör. `small`, `large`. |
| `name` | text | hayır | Ekranda görünen ad. |
| `price_usd_cents` | bigint | hayır | Güncel fiyat, dolar cent olarak. |
| `credits` | bigint | hayır | Paketteki kredi. |
| `validity_days` | integer | evet | Satın alındıktan kaç gün sonra biteceği. Boşsa süresizdir. |
| `is_active` | boolean | hayır | Satışta mı? Paket silinmez, `false` yapılır. |
| `created_at` | timestamptz | hayır | Oluşturulma zamanı. |
| `updated_at` | timestamptz | hayır | Son değişiklik zamanı. |

Kurallar:

- `code` benzersizdir (UNIQUE).
- `price_usd_cents > 0`, `credits > 0`, `validity_days > 0` (CHECK).

### `tbl_subscriptions` — abonelikler

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `workspace_id` | uuid | hayır | Abone olan çalışma alanı. FK değildir. |
| `plan_id` | uuid | hayır | Abone olunan plan. FK → `tbl_plans.id`. |
| `status` | text | hayır | `active` (aktif), `canceled` (iptal edildi, dönem sonuna kadar sürüyor), `ended` (bitti). |
| `started_at` | timestamptz | hayır | Aboneliğin başladığı zaman. |
| `canceled_at` | timestamptz | evet | Kullanıcının iptal düğmesine bastığı zaman. |
| `ended_at` | timestamptz | evet | Aboneliğin bittiği zaman. |

Kurallar:

- `status` yalnızca yukarıdaki üç değerden biri olabilir (CHECK).
- `status` `active` değilse `canceled_at` dolu olmalıdır, `status = ended` ise `ended_at` dolu olmalıdır (CHECK).
- Bir çalışma alanının bitmemiş en fazla bir aboneliği olabilir (koşullu UNIQUE: `workspace_id`, yalnızca `status != ended` olanlar).

Abonelik, rezerv gibi bir takip kaydıdır, durumu değişebilir. Para ve kredi hareketi bu tabloda tutulmaz.

### `tbl_subscription_periods` — abonelik dönemleri

Her ay için bir satır. Ayın fiyatı ve kredisi buraya kopyalanır. O ayın kredi tahsisi bu satırı gösterir (`tbl_credit_grants.source_ref`).

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `subscription_id` | uuid | hayır | Ait olduğu abonelik. FK → `tbl_subscriptions.id`. |
| `period_start` | timestamptz | hayır | Dönemin başlangıcı. |
| `period_end` | timestamptz | hayır | Dönemin sonu. Abonelik kredisi bu anda biter. |
| `price_usd_cents` | bigint | hayır | Bu dönem için alınan fiyat, plandan **kopya**. |
| `credits` | bigint | hayır | Bu dönem verilen kredi, plandan **kopya**. |
| `features` | text[] | hayır | Bu dönem geçerli özellikler, plandan **kopya**. Plana özellik eklenip çıkarılırsa yenilemede uygulanır. |
| `created_at` | timestamptz | hayır | Satırın yazıldığı zaman. |

Kurallar:

- `period_end > period_start` (CHECK).
- `(subscription_id, period_start)` benzersizdir (UNIQUE). Aynı ay iki kez açılamaz.
- Satırlar değiştirilmez ve silinmez.

## Index'ler (plan ve abonelik)

| Index | Hangi soru için |
| --- | --- |
| `tbl_subscriptions (workspace_id)`, yalnızca `status != ended` olanlar (koşullu UNIQUE bunu zaten sağlar) | "Bu çalışma alanının geçerli aboneliği hangisi?" |
| `tbl_subscription_periods (subscription_id, period_start)` (UNIQUE kuralı bunu zaten sağlar) | "Bu aboneliğin dönemleri" |
| `tbl_subscription_periods (period_end)` | "Bugün biten dönemler hangileri?" (yenileme işi) |

## Akışlar (plan ve abonelik)

### Abone olma

1. Ödeme alınır (ödeme tabloları sonra eklenecek).
2. `tbl_subscriptions` tablosuna `status = active` olan bir satır yazılır.
3. İlk dönem açılır: plandaki fiyat ve kredi `tbl_subscription_periods` tablosuna kopyalanır.
4. `tbl_credit_grants` tablosuna `source = subscription`, `source_ref = dönemin id'si`, `expires_at = period_end` olan bir tahsis yazılır.
5. 2–4. adımlar aynı transaction içindedir.

### Aylık yenileme (zamanlanmış iş)

1. Dönemi biten abonelikler bulunur.
2. Abonelik `active` ise ödeme alınır, yeni dönem plandaki **güncel** fiyat ve krediyle açılır, yeni tahsis yazılır.
3. Abonelik `canceled` ise para çekilmez, yeni dönem açılmaz, abonelik `ended` olur ve `ended_at` dolar.
4. İş iki kez çalışsa bile `(subscription_id, period_start)` ve `(source, source_ref)` UNIQUE kuralları aynı ayın iki kez açılmasını ve iki kez kredi verilmesini engeller.

### İptal

Abonelik `canceled` olur, `canceled_at` dolar. Kullanıcı, parasını ödediği dönemin sonuna kadar kredisini kullanmaya devam eder. Dönem bitince abonelik kredisi gece işiyle düşer (bkz. kredi akışları).

### Abonelik bitince ek paket kredisi

Ek paket kredisi abonelikten bağımsızdır. Abonelik bitse de süresi dolana kadar kullanılır. Bakiye hesabı abonelik durumuna bakmaz, yalnızca tahsislerin süresine bakar.

## Verilen kararlar

- Kredi girişi ve kredi düşüşü ayrı tablolarda tutulur. Girişler her zaman pozitif, düşüşler her zaman negatiftir.
- Her düşüş, hangi tahsisten düştüğünü gösterir. Süresi en erken dolan tahsis önce harcanır.
- Kredi miktarları tam sayıdır (`bigint`). Float kullanılmaz.
- Mesajın hangi modelle üretildiği ve dolar maliyeti burada tutulmaz. Bunlar `usage` servisinin işidir. `billing` yalnızca kaç kredi düştüğünü bilir.
- Başka servislerin kimlikleri (`workspace_id`, `ref_id`) sütun olarak tutulur ama FK değildir.
- `source_ref` FK değildir, çünkü kaynağa göre farklı tabloları gösterir (abonelik dönemi, ödeme). Tekrarı UNIQUE kuralı engeller.
- Fiyat ve kredi, satış anında kayda kopyalanır. Menüdeki fiyat değişince geçmiş kayıtlar değişmez.
- Fiyat zammı mevcut abonelere bir sonraki yenilemede uygulanır.
- İptal edilen abonelik, ödenmiş dönemin sonuna kadar sürer, sonra yenilenmez.
- Ek paket yalnızca geçerli aboneliği (`active` ya da `canceled`) olan çalışma alanlarına satılır. Ücretsiz ilk mesaj dışında abonesiz kullanım yoktur.
- Plan ve paket silinmez, `is_active = false` yapılır.
- Fiyatlar dolar cent olarak tutulur, tahsilat o günün kuruyla TL yapılır (yasal teyit ve ADR 0006 bekliyor).

- Olayla dolar maliyeti (`cost`, USD mikro-cent) gelir; `billing` bunu krediye kendisi çevirir. Model fiyatlarının kopyası bu serviste tutulmaz. Ücretsiz deneme mesajında `reservation_id` boştur; `billing` bu olayı atlar (karar 2026-12-08). Kredi sistemi Faz 5'te gelene kadar üye mesajlarında da `reservation_id` boştur. Bu olaylar `billing`'in kuyruğunda birikir, `billing` ilk açıldığında onları da aynı kuralla atlar (karar 2026-12-10).
- Rezervin süresi işe göre değişir: isteyen servisin bildirdiği süre sınırı + 10 dakika pay. Süresi dolmuş rezerve geç gelen "tamamlandı" haberi yine kesinleştirilir; geç gelen "hata" haberi bir şey değiştirmez. İlke: rezerv bir güvencedir, fatura gerçek kullanımdır (karar 2026-12-09).

## Açık sorular

- 1 kredi neye eşittir (kredi birimi)? Şema bu karardan bağımsızdır.
- Gerçek kredi tahmini krediden fazla çıkar ve kullanılabilir kredi yetmezse ne olacak? (Öneri: kalan kadar düşülür, fark kayda geçer, açık kapatılmaz.) Geç gelen haberde de aynı durum oluşabilir. Faz 5'te kredi birimiyle birlikte karar verilecek.
- Ek paket kredisinin bir son kullanma tarihi olacak mı, yoksa süresiz mi?
- `trial` kaynağı ne için kullanılacak? Anonim ilk mesaj krediye dokunmuyor (deneme hakkı düşüyor). Bu kaynak üyelere hediye kredi için mi olacak?
- `tbl_processed_events` ve gönderilmiş `tbl_outbox` kayıtları ne kadar süre saklanacak?
- Fiyat zammı abonelere ne kadar önce ve nasıl bildirilmeli (tüketici mevzuatı, avukat/danışman)?
- Dönem ortasında plan değişikliği (Temel → Pro ya da tersi) nasıl olacak?
- Yenilemede ödeme başarısız olursa abonelik hangi duruma geçecek? Ödeme tablolarıyla birlikte karar verilecek.
