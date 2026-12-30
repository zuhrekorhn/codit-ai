# billing servisi — veritabanı şeması

Durum: kredi girişleri, hareketler, rezerv (#457) ve `tbl_spendings` (#467) açık. `tbl_processed_events` (#472) ve günün sayacı `tbl_daily_spending` (#486) ve sınırları `tbl_spending_limits` (#487) de açık. Planların ve ek paketlerin menüsü de açık (#963, #964). Abonelik tablolarını #359'da açacağım. Veritabanı: PostgreSQL, yalnızca `billing` servisine ait (`billing`).

Bu belge `billing` servisinin tablolarını anlatır: kredi girişleri, kredi hareketleri ve rezervler; günlük harcama freni; planlar, paketler ve abonelikler. Uçların ve kuralların sözleşmesi `contracts/openapi/billing.yaml` dosyasındadır. Ödeme ve fatura tabloları, sanal POS ve e-Arşiv bilgileri netleşince eklenecek. Başka hiçbir servis bu tablolara erişmez.

## Temel fikir

- Kredi tek bir "bakiye" sayısı olarak tutulmaz (ADR 0005).
- Hesaba kredi **girdiğinde** `tbl_credit_grants` tablosuna bir satır eklenir (+).
- Kredi **düştüğünde** `tbl_credit_transactions` tablosuna bir satır eklenir (−).
- Bu iki tablodaki satırlar hiçbir zaman silinmez ve değiştirilmez. Düzeltme gerekirse yeni bir satır eklenir. Bunu bir tetikleyiciyle veritabanı da denetler. Yalnızca `note` sütunu boşaltılabilir, çünkü not kişisel veri taşıyabilir ve hesap silinince temizlenmesi gerekir.
- Kredi binde bire kadar tutulur. Adı `_millicredits` ile biten sütunların değeri sabittir: 1 milikredi = 100 mikro-cent. Ekrandaki kredi sayısı ise panelden değişen orana bağlıdır (`tbl_credit_rate`). Başlangıçta 1 dolar 1.000 kredidir, yani 1 kredi 1.000 milikredidir. Bu belgedeki kredi sayıları bu orana göredir. Maliyet milikrediye yukarı yuvarlanır. Kısa bir mesaj 1 kredinin çok altında kaldığı için tam kredi tutmadım (karar 2026-12-19).
- Günlük harcama freni krediden ayrı tutulur ve dolar sayar. Misafirin kredisi yoktur, ama mesajı frene girer.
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
        text name
        bigint price_usd_cents
        bigint millicredits
        text_array features
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }
    tbl_credit_packs {
        uuid id PK
        text name
        bigint price_usd_cents
        bigint millicredits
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
        bigint amount_millicredits
        text note "NULL: açıklama yok"
        timestamptz granted_at
        timestamptz expires_at "NULL: süresiz"
    }
    tbl_credit_transactions {
        uuid id PK
        uuid workspace_id
        uuid grant_id FK
        text type
        bigint amount_millicredits
        uuid reservation_id FK "NULL: harcama değil"
        text note "NULL: açıklama yok"
        timestamptz created_at
    }
    tbl_credit_reservations {
        uuid id PK
        uuid workspace_id
        text source
        uuid ref_id
        boolean is_free
        bigint estimated_millicredits
        bigint actual_millicredits "NULL: henüz kesinleşmedi"
        bigint uncovered_millicredits "NULL: henüz kesinleşmedi"
        text status
        timestamptz created_at
        timestamptz expires_at
        timestamptz closed_at "NULL: hâlâ açık"
    }
    tbl_spendings {
        text source PK
        uuid ref_id PK
        uuid workspace_id "NULL: misafir ya da iptal izi"
        uuid trial_session_id "NULL: üye ya da iptal izi"
        text kind "NULL: sohbet"
        int max_duration_seconds "NULL: iptal izi"
        date day
        boolean is_free
        bigint estimated_cost
        bigint reported_cost "NULL: olay gelmedi"
        bigint counted_cost
        text status
        timestamptz created_at
        timestamptz expires_at
        timestamptz occurred_at "NULL: olay gelmedi"
    }
    tbl_daily_spending {
        date day PK
        bigint total_spent_cost
        bigint total_reserved_cost
        bigint free_spent_cost
        bigint free_reserved_cost
        bigint free_guest_spent_cost
    }
    tbl_spending_limits {
        boolean id PK "tek satır"
        bigint total_limit_cost
        bigint free_limit_cost
        bigint free_workspace_limit_cost
        integer max_open_answers
        integer workspace_share_percent
        timestamptz updated_at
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

`tbl_outbox` ve `tbl_processed_events` iş tablosu değil, altyapı tablosudur. Diğer tablolara bağlı değildirler. Çizimde olmayan `tbl_credit_rate`, `tbl_welcome_settings`, `tbl_welcome_skips`, `tbl_audit_logs`, `tbl_idempotency_keys` ve `tbl_deleted_accounts` da böyledir. `tbl_spendings`'in rezervle FK'si yoktur, ikisi `(source, ref_id)` ile eşleşir. `tbl_credit_packs` şimdilik başka bir tabloya bağlı değildir; paket satın alma kaydı ödeme tablolarıyla birlikte eklenecek. `source_ref` bağlantısı FK değildir (bkz. verilen kararlar).

## Tablolar

### `tbl_credit_grants` — kredi girişleri (tahsisler)

Hesaba kredi her girdiğinde bir satır. Telefon hattındaki "kalan paketlerim" listesi gibi: her paketin kendi miktarı ve bitiş tarihi vardır.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `workspace_id` | uuid | hayır | Kredinin sahibi olan çalışma alanı. `account` servisinin verisi olduğu için FK değildir. |
| `source` | text | hayır | Kredi nereden geldi: `subscription` (abonelik), `pack` (ek paket), `trial` (hoş geldin kredisi), `adjustment` (elle verilen kredi). |
| `source_ref` | uuid | evet | Krediyi doğuran kaydın kimliği (ör. abonelik dönemi ya da ödeme). Hoş geldin kredisinde `workspace_id`'nin kendisidir. `adjustment` satırında boştur. |
| `amount_millicredits` | bigint | hayır | Giren kredi miktarı. Her zaman pozitiftir. Sonradan değişmez. |
| `note` | text | evet | Açıklama. `adjustment` satırında neden verildiği yazılır. |
| `granted_at` | timestamptz | hayır | Kredinin hesaba girdiği zaman. |
| `expires_at` | timestamptz | evet | Kredinin geçersiz olacağı zaman. Abonelik kredisinde dönem sonudur. Boşsa süresizdir. |

Kurallar:

- `amount_millicredits > 0` (CHECK).
- `source` yalnızca yukarıdaki dört değerden biri olabilir (CHECK).
- `source` `adjustment` değilse `source_ref` dolu olmalıdır (CHECK).
- `(source, source_ref)` benzersizdir (UNIQUE). Aynı ödeme ya da aynı abonelik dönemi için iki kez kredi verilemez.
- `expires_at` doluysa `granted_at`'ten sonra olmalıdır (CHECK).
- `(id, workspace_id)` benzersizdir (UNIQUE). Hareketin, tahsisiyle aynı çalışma alanında olmasını sağlayan FK bunu kullanır. Rezerv tablosunda da aynısı var.

Bilinçli olarak tutulmayanlar:

- Kalan kredi: `amount_millicredits` + o tahsise ait hareketlerin toplamıdır, istendiğinde hesaplanır. Ayrı bir sütunda tutulursa iki değer birbirini tutmayabilir.

### `tbl_credit_transactions` — kredi hareketleri (defter)

Kredi her düştüğünde bir satır. Banka dökümü gibi okunur. Her satır hangi tahsisten düştüğünü gösterir.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `workspace_id` | uuid | hayır | Çalışma alanı. Tahsisteki ile aynıdır, sorguları kolaylaştırmak için burada da tutulur. |
| `grant_id` | uuid | hayır | Kredinin düştüğü tahsis. FK, `workspace_id` ile birlikte `tbl_credit_grants` satırını gösterir. |
| `type` | text | hayır | `spend` (mesaj harcaması), `expire` (süresi doldu), `revoke` (yönetici geri aldı). |
| `amount_millicredits` | bigint | hayır | Düşen kredi. Her zaman negatiftir (32 kredi için `-32000`). |
| `reservation_id` | uuid | evet | Harcamanın ait olduğu rezerv. FK, `workspace_id` ile birlikte `tbl_credit_reservations` satırını gösterir. Yalnızca `spend` satırında doludur. |
| `note` | text | evet | Açıklama. `revoke` satırında nedeni yazılır. |
| `created_at` | timestamptz | hayır | Hareketin zamanı. |

Kurallar:

- `amount_millicredits < 0` (CHECK). Kredi eklemek bu tablonun işi değildir: geri verilecek kredi `tbl_credit_grants` tablosuna `adjustment` olarak yeni bir satırla girer.
- `type` yalnızca yukarıdaki üç değerden biri olabilir (CHECK).
- `type = spend` ise `reservation_id` dolu, değilse boş olmalıdır (CHECK).
- Bir tahsis için en fazla bir `expire` satırı olabilir (koşullu UNIQUE: `grant_id`, yalnızca `type = expire` olanlar).
- Bir rezerv aynı tahsisten yalnızca bir kez düşebilir (koşullu UNIQUE: `reservation_id`, `grant_id`, yalnızca `type = spend` olanlar). Kesinleştirme kodundaki bir hata aynı cevabı iki kez düşemesin diye bunu veritabanı da denetler.
- Bir tahsisin kalan kredisi sıfırın altına düşemez. Bu kural birden çok satıra baktığı için CHECK ile yazılamaz. Uygulama, harcamadan önce çalışma alanının kilidini alır ve kalanı kontrol eder.

Bir harcama iki tahsise bölünürse iki satır yazılır. Örnek: A tahsisinde 20, B'de 500 kredi var, mesaj 32 tutuyor. `A: -20` ve `B: -12` diye aynı `reservation_id` ile iki satır eklenir.

### `tbl_credit_reservations` — kredi rezervleri

Mesaj modele gitmeden önce tahmini kredi burada kenara ayrılır. Kartta otel provizyonu gibi çalışır: kredi henüz düşmemiştir ama başka bir mesaj kullanamaz.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. `chat` bu kimliği `tbl_messages.reservation_id` sütununda, `media-jobs` kendi iş kaydında saklar. |
| `workspace_id` | uuid | hayır | Çalışma alanı. |
| `source` | text | hayır | Rezervi isteyen: `chat` (sohbet cevabı) ya da `media` (görsel, video işi). |
| `ref_id` | uuid | evet | Rezervin ait olduğu şey: `chat` için `assistant` mesajının kimliği, `media` için iş kimliği. Başka servisin verisi, FK değildir. Hesap silindikten 7 gün sonra boşaltılır. |
| `is_free` | boolean | hayır | Mesaj ücretsiz sayılıyor mu? Rezerv açılırken belirlenir, sonra değişmez. |
| `estimated_millicredits` | bigint | hayır | Kenara ayrılan tahmini kredi. |
| `actual_millicredits` | bigint | evet | Cevap bitince kullanıcıdan gerçekten düşen kredi. Yalnızca `settled` durumunda doludur. |
| `uncovered_millicredits` | bigint | evet | Gerçek maliyetin kullanıcının kredisinin yetmediği kısmı. Platform gideridir. Yalnızca `settled` durumunda doludur, çoğunlukla 0'dır. |
| `status` | text | hayır | `open` (açık), `settled` (kesinleşti), `cancelled` (iptal), `expired` (süresi doldu). |
| `created_at` | timestamptz | hayır | Rezervin açıldığı zaman. |
| `expires_at` | timestamptz | hayır | Bu zamana kadar haber gelmezse rezerv kendiliğinden düşer. Rezervi isteyen servisin bildirdiği süre sınırı + 10 dakika güvenlik payı (ör. sohbet 5 + 10 = 15 dk, video 20 + 10 = 30 dk). |
| `closed_at` | timestamptz | evet | Rezervin kapandığı (kesinleştiği, iptal edildiği ya da süresinin dolduğu) zaman. Açıkken boştur. |

Kurallar:

- `(source, ref_id)` benzersizdir (UNIQUE). Bir mesaj ya da iş için tek rezerv olur. Aynı olay iki kez gelse bile ikinci kez kredi düşmez.
- `estimated_millicredits >= 0`, `actual_millicredits >= 0`, `uncovered_millicredits >= 0` (CHECK). Ücretsiz bir modelin tahmini 0 olabilir.
- `source` yalnızca `chat` ya da `media`, `status` yalnızca yukarıdaki dört değerden biri olabilir (CHECK).
- `status = settled` ise `actual_millicredits` ve `uncovered_millicredits` dolu, değilse boş olmalıdır (CHECK).
- `status = open` ise `closed_at` boş, değilse dolu olmalıdır (CHECK).
- `status = open` ise `ref_id` dolu olmalıdır (CHECK).
- `expires_at`, `created_at`'ten sonra olmalıdır (CHECK).
- Durum yalnızca `open` iken değişebilir. Tek istisna: süresi dolmuş (`expired`) bir rezerv için geç gelen "tamamlandı" haberi rezervi `settled` yapar (bkz. Kesinleştirme). Kapanmış rezerv tekrar `open` olmaz.

### `tbl_spendings` — frene giren işler

Günlük frene giren her iş için bir satır. Üyenin ve misafirin cevabı aynı yoldan geçer. Kredi rezervinden ayrı durur, çünkü misafirin rezervi yoktur ve rezervin süresi dolsa da tutar frende kalır.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `source`, `ref_id` | text, uuid | hayır | Birincil anahtar. Anlamları rezervdekiyle aynıdır. Burada bir kaynak daha var: `model`, yani mesajın türüne bakan ya da uzun sohbeti özetleyen istek. |
| `workspace_id` | uuid | evet | Üyenin çalışma alanı. Misafirde boştur. |
| `trial_session_id` | uuid | evet | Misafirin deneme oturumu. Üyede boştur. |
| `kind` | text | evet | `image` ya da `video`. Sohbette boştur. |
| `max_duration_seconds` | integer | evet | İstekte gelen süre sınırı. Aynı isteğin tekrarını tanımak için tutulur. |
| `day` | date | hayır | İşin sayıldığı gün, İstanbul saatiyle. Sonra değişmez. |
| `is_free` | boolean | hayır | Ücretsiz sınıra da sayılıyor mu? Misafirde hep `true`. |
| `estimated_cost` | bigint | hayır | Tahmini maliyet (USD mikro-cent). |
| `reported_cost` | bigint | evet | Olayda gelen `cost` ile `platform_cost` toplamı. |
| `counted_cost` | bigint | hayır | Frende sayılan tutar. Olay gelene kadar tahmindir. Sonra bildirilen tutardır, olayda `cost_unknown` varsa ikisinin büyüğüdür. İptalde 0'dır. İptal edilmiş işe sonradan olay gelirse yalnızca bildirilen tutar sayılır. |
| `status` | text | hayır | `open` (sonuç bekleniyor), `reported` (olay geldi), `cancelled` (modele hiç gidilmedi). |
| `created_at`, `expires_at` | timestamptz | hayır | Açıldığı zaman ve rezervle aynı süre sonu. |
| `occurred_at` | timestamptz | evet | Olayın zamanı, yani cevabın bittiği an. Olay gelmediyse boştur. Günlük toplamı `usage` ile karşılaştırmak için tutulur. Sütun eklenmeden önce biten işlerde de boş kalır. |

Kurallar:

- `model` kaynaklı satırın sahibi yoktur, hep `reported` durumundadır ve ücretsiz sayılmaz (CHECK). Kredisi düşmez, tutarı yalnızca sitenin günlük toplamına eklenir. Yöneticinin denemesi ve soru seti yazılmaz, onların sınırı ayrıdır (karar 2026-12-23). Tutarı öğrenilemeyen istek de yazılmaz.
- `model` satırı ve iptal izi dışında `workspace_id` ile `trial_session_id`'den tam olarak biri doludur (CHECK).
- `kind` yalnızca `media` işinde doludur, `cancelled` satırda boş kalabilir (CHECK).
- `reported_cost` yalnızca `reported` durumunda doludur (CHECK). Tutarlar eksi olamaz (CHECK).
- İptal rezervden önce gelirse `cancelled` durumunda, sahibi boş bir satır yazılır. Tutarları 0, `is_free` değeri `false` olur, `expires_at` açıldığı zamanla aynı yazılır, sayaçlara dokunmaz. İz, boş `max_duration_seconds` ile tanınır. Sonra gelen rezerv bu satırı görür ve açılmaz.
- `cancelled` satıra gerçek bir harcama gelirse satır yine `reported` olur ve tutar frene yazılır. Satır bir izse sahibi ve `kind` olaydan doldurulur, misafirde `is_free` `true` yapılır. `day` izin günü olarak kalır.
- Satır 7 gün sonra silinir. Günün toplamı `tbl_daily_spending`'de kalır.

### `tbl_daily_spending` — günün sayaçları

Her gün için bir satır. `tbl_spendings`'in toplamıdır, her istekte bütün günü toplamamak için tutulur. Aynı transaction'da güncellenir, gece kontrolü (#323) ikisini karşılaştırır.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `day` | date | hayır | Birincil anahtar, İstanbul saatiyle gün. |
| `total_spent_cost`, `total_reserved_cost` | bigint | hayır | Bütün işlerin harcanan ve ayrılan tutarı (USD mikro-cent). |
| `free_spent_cost`, `free_reserved_cost` | bigint | hayır | Bunların ücretsiz işlere ait kısmı. |
| `free_guest_spent_cost` | bigint | hayır | Ücretsiz harcamanın misafirlere ait kısmı. |

Sınır denetimi ile artırma tek bir koşullu `UPDATE` ile yapılır ve transaction'ın son adımıdır. Böylece bütün isteklerin beklediği bu satır çok kısa kilitli kalır. Yerelde sınır denetimi açıkken ölçtüm (#488). Saniyede 50 istekte rezervlerin %95'i 17 ms'den kısa sürdü. Aynı anda gelen 200 istekte süre 1,5 ile 1,9 saniye arasındaydı. Sayaç hiç yokken de 0,7 ile 1,3 saniye sürüyordu. Orada beklenen sayaç değil, isteklere sırayla bakan tek `billing` süreci. Bu yüzden sayacı parçalara bölmedim.

Sayaç yanlışlıkla eksik kalmışsa çıkarma eksiye düşürmez, 0'da durur ve log'a `billing.spending_counter_drifted` yazılır. Üyenin kredisi sayaç yüzünden kesinleşmeden kalmaz (karar 2026-12-20). Sayacı yeniden kurma yolu [README](README.md#günün-sayacını-yeniden-kurma) dosyasındadır.

Günün satırı yoksa artırmadan hemen önce `INSERT ... ON CONFLICT DO NOTHING` ile açılır. Yoksa günün ilk isteği "sınır doldu" sanılırdı. Gün, isteğin başında bir kez hesaplanır ve her adımda aynı değer kullanılır. Panel, satırı olmayan günde 0 gösterir.

### `tbl_spending_limits` — günlük sınırlar

Tek satırlık ayar tablosu. Başlangıç değerlerini migration yazar: genel 5 dolar, ücretsiz 2 dolar, çalışma alanı başına ücretsiz 0,10 dolar (100 kredi). `0 <= free_workspace_limit_cost <= free_limit_cost <= total_limit_cost` olmalıdır (CHECK). Değişikliğin geçmişi denetim kaydındadır. Sınırı değiştiren istek satırı `FOR UPDATE` ile kilitler, yoksa aynı anda gelen iki değişiklikte kayda yanlış eski değer yazılırdı. İstek, yöneticinin gördüğü `updated_at` değerini de taşır. Sınırlar o arada değiştiyse hiçbir şey yazılmaz ve uç 409 döner (#1079).

Üyenin tek bir ücretsiz cevabının tahmini de `free_workspace_limit_cost`'u aşamaz (karar 2026-12-20). Hoş geldin kredisi 0,50 dolarlık bir tahmini karşılar. Bu tavan olmasaydı dört yeni üyenin birer uzun mesajı 2 dolarlık ücretsiz sınırın hepsini ayırırdı ve herkes beklerdi. Tahmin tavanı aşınca `chat` daha kısa bir cevap ister.

Son iki sütun her çalışma alanına ayrı uygulanır (#1041):

- `max_open_answers`: aynı anda sürebilecek cevap ve görsel sayısı. 3 ile başlar, 1 ile 20 arasındadır. Sayımda güne bakılmaz, çünkü gece yarısından önce başlayan cevap da sürüyor olabilir. Sonucu gelmeden süresi dolan iş sayılmaz.
- `workspace_share_percent`: alanın genel günlük sınırdan kullanabileceği yüzde. 100 ile başlar, yani sınır kapalıdır. 10 ile 100 arasındadır. İlk satıştan önce 25'e indireceğim (karar 2026-12-29). Yoksa tek bir üye bütün sitenin günlük sınırını bitirebilir.

### `tbl_credit_rate` — kredi oranı

Tek satırlık ayar. `credits_per_usd`, 1 doların ekranda kaç kredi olarak göründüğüdür: kredi = milikredi × oran / 1.000.000. Başlangıç değerini migration yazar: 1.000. Oran 1.000.000'u tam böler (CHECK), yoksa 1 kredi tam sayı milikredi olmazdı.

Oran yalnızca ekrandaki sayıyı değiştirir. Defterdeki satırlar, rezervler, günlük fren ve kimsenin kullanım hakkı değişmez. Bu yüzden satış başlayınca oranı kilitlemiyorum (karar 2026-12-27). Hiçbir hesap bu tabloya bakmaz, oran bakiye cevabıyla arayüze gider ve çarpma orada yapılır.

Yönetici kredi verirken ya da hoş geldin kredisini değiştirirken ekranındaki oranı da gönderir. Oran o sırada değiştiyse istek 409 `credit_rate_changed` alır. Yoksa eski orana göre yazdığı sayı başka bir tutar olarak kaydedilirdi.

### `tbl_welcome_settings` ve `tbl_welcome_skips` — hoş geldin kredisi

- `tbl_welcome_settings`: tek satırlık ayar. `is_enabled` kredinin verilip verilmediğini, `amount_millicredits` miktarını tutar ve sıfırdan büyüktür (CHECK). Kapalıyken de miktar saklanır. Başlangıç değerini migration yazar: açık, 500 kredi. Değişikliğin geçmişi denetim kaydındadır.
- `tbl_welcome_skips`: kredi kapalıyken gelen alanlar (`workspace_id` ve `created_at`). Süreyle silinmez, yoksa o alana sonradan kredi yazılırdı. Hesap silinince silinir.

### `tbl_audit_logs`, `tbl_idempotency_keys` ve `tbl_deleted_accounts`

- `tbl_audit_logs`: elle verilen ve geri alınan krediler ile hoş geldin kredisi, kredi oranı ve sınır değişiklikleri, değişiklikle aynı transaction'da yazılır. Tanımı bütün servislerde aynıdır ([ADR 0008](../../docs/adr/0008-admin-denetim-kaydi.md)). Notun metni kayda girmez.
- `tbl_idempotency_keys`: yalnızca elle kredi verme ucu kullanır. Sahibi (`scope_id`) yöneticinin `uid` değeridir. Anahtar, isteğin hash'i, açılan kredi girişinin kimliği ve zaman tutulur. Hash şifrelenmez, çünkü içindeki not zaten `tbl_credit_grants`'ta düz duruyor. 24 saat sonra silinir.
- `tbl_deleted_accounts`: silinmiş hesapların ve çalışma alanlarının listesi, tanımı `libs/platform` içindedir. Listedeki alana hoş geldin kredisi yazılmaz, rezerv açılmaz.

### `tbl_outbox` ve `tbl_processed_events`

Sütunları ve saklama süreleri `chat` servisindekiyle aynıdır, bkz. [chat şeması](../chat/SCHEMA.md). `billing` şimdilik olay yayınlamaz; `credit.settled` ve `payment.succeeded` planlanmıştır ama dinleyenleri yoktur (bkz. `contracts/events/README.md`). Ödeme geldiğinde kredi aynı transaction içinde verilir, kendine olay göndermez. Dinlediği `message.completed`, `message.failed`, `media.completed`, `media.failed` ve `user.deleted` olaylarını işledikten sonra `tbl_processed_events` tablosuna yazar.

## Bakiye nasıl hesaplanır

- **Bir tahsisin kalanı** = tahsisin `amount_millicredits` değeri + o tahsise ait hareketlerin toplamı (hareketler negatif olduğu için toplam düşer).
- **Kredi (defter bakiyesi)** = süresi geçmemiş tahsislerin kalanlarının toplamı.
- **Kullanılabilir kredi** = kredi − açık ve `expires_at` zamanı geçmemiş rezervlerin `estimated_millicredits` toplamı. Sonuç eksi çıkarsa 0 sayılır.
- **Kullanılabilir ücretli kredi** = hoş geldin kredisi dışındaki tahsislerin kalanı − açık ücretli rezervler − açık ücretsiz rezervlerin hoş geldin kredisini aşan kısmı. Bu tutar tahmini karşılıyorsa mesaj ücretli, karşılamıyorsa ücretsiz sayılır.

Yeni bir mesaj kullanılabilir krediye göre kabul edilir ya da reddedilir. Süresi geçmiş tahsis ve rezervler, durumlarını güncelleyen saatlik işi beklemeden hesap dışında kalır.

## Index'ler

| Index | Hangi soru için |
| --- | --- |
| `tbl_credit_grants (workspace_id, expires_at)` | "Bu çalışma alanının kredileri hangileri, önce hangisi bitiyor?" |
| `tbl_credit_grants (source, source_ref)` (UNIQUE kuralı bunu zaten sağlar) | "Bu ödeme için kredi verildi mi?" |
| `tbl_credit_transactions (grant_id)`, içinde `amount_millicredits` de var | "Bu tahsisten ne kadar düştü?" |
| `tbl_credit_transactions (workspace_id, created_at, id)` | "Kredi hareketlerimi en yeniden eskiye göster" |
| `tbl_credit_reservations (workspace_id)`, yalnızca `status = open` olanlar | "Bu çalışma alanının açık rezervleri ne kadar?" |
| `tbl_credit_reservations (expires_at)`, yalnızca `status = open` olanlar | "Süresi dolan rezervler hangileri?" (saatlik iş) |
| `tbl_spendings (workspace_id, day)`, yalnızca `is_free` olanlar | "Bu çalışma alanı bugün ne kadar ücretsiz harcadı?" |
| `tbl_spendings (workspace_id)`, yalnızca `status = open` olanlar | "Süresi dolan krediyi kullanabilecek, sonucu beklenen iş var mı?" (saatlik iş) |
| `tbl_spendings (created_at)` | "7 günü dolan satırlar hangileri?" (temizlik) |
| `tbl_outbox (next_attempt_at)`, yalnızca `published_at IS NULL` olanlar | "Gönderilme sırası gelmiş olaylar hangileri?" |

## Akışlar

### Kilit sırası

Krediyi, rezervi ya da fren kaydını değiştiren her akış önce çalışma alanının kilidini alır. Rezerv açma, kesinleştirme, iptal, elle kredi, geri alma, saatlik iş ve hesap silme buna dahildir. Kilitler her yerde aynı sırayla alınır: çalışma alanı, `tbl_spendings` satırı, günün sayacı. Sıra farklı olsaydı iki akış birbirini sonsuza kadar bekleyebilirdi.

- Kilit satıra değil, çalışma alanının kimliğine konur (`pg_advisory_xact_lock`). Hiç kredisi olmayan alanda kilitlenecek bir satır yoktur.
- Kilit transaction'ın ilk adımıdır. Kredi ve rezervler kilitten sonra okunur ve izolasyon düzeyi READ COMMITTED kalır. REPEATABLE READ'de veriler kilit beklenirken eskirdi.
- Kilit en fazla 3 saniye beklenir, aşılırsa istek 503 alır. Böylece meşgul tek bir alan bütün bağlantıları doldurup diğer üyeleri durduramaz.
- Saat, kilit alındıktan sonra bir kez okunur (`clock_timestamp()`). Süre kontrolü ve yazılan satırların zamanı aynı değeri kullanır. `now()` transaction'ın başladığı andır, kilit beklenince geride kalır.

İptal isteğinde çalışma alanı gelmez. `billing` önce iptal izini yazmayı dener. Kayıt zaten varsa iz yazılmaz, alan kayıttan okunur ve kilit alınır. Kayıt, yalnızca hâlâ açıksa kapatılır. Misafirde çalışma alanı yoktur, sıra `tbl_spendings` satırıyla başlar.

### Rezerv açma (chat ya da media-jobs → billing, HTTP)

1. `chat` (mesaj kimliğiyle) ya da `media-jobs` (iş kimliği ve iş türüyle: `image`, `video`) rezerv ister. İstek tahmini **maliyeti** taşır (USD mikro-cent), krediyi değil: tahmini fiyatı bilen `model` yapar, isteyen servis tutarı olduğu gibi iletir. `billing` bu tutarı milikrediye kendisi çevirir ve `estimated_millicredits`'e yazar. Böylece kredi birimi yalnızca bu serviste bilinir; birim değişirse başka servis etkilenmez (karar 2026-12-09). İstekte işin süre sınırını da bildirir (sohbet cevabı 5 dk, görsel 5 dk, video 20 dk). Süre sınırlarını işi yapan servis bilir; `billing` bu sayıları ayrıca tutmaz.
2. Aynı `(source, ref_id)` ile bir kayıt varsa yeni iş yapılmaz, sözleşmedeki cevap döner. Yoksa `billing` çalışma alanına özel bir kilit alır. Böylece iki mesaj aynı krediyi birlikte ayıramaz. Kilidi alınca kayda yeniden bakar, çünkü aynı istek beklerken işlenmiş olabilir. Alanın hoş geldin kredisi henüz yazılmadıysa bu adımda yazılır.
3. Paketler gelince (#324) devreye girer: istek görsel ya da video içinse, çalışma alanının geçerli abonelik döneminin `features` listesinde bu tür yoksa rezerv açılmaz ve "planınız bu özelliği içermiyor" döner.
4. Kullanılabilir kredi yetmezse rezerv açılmaz, "kredi yetersiz" döner ve model çağrılmaz. 2. adımda verilen hoş geldin kararı kalır, yalnızca rezervin adımları geri alınır (karar 2026-12-27).
5. Mesaj ücretsiz sayılıyorsa çalışma alanının günlük ücretsiz sınırına bakılır. Bu hesapta yalnızca olayda bildirilen tutarlar ve süresi dolmamış açık işler sayılır.
6. `tbl_spendings` satırı ve `status = open` olan rezerv satırı eklenir (`expires_at` = şimdi + süre sınırı + 10 dk).
7. Son adımda günün sayacı artırılır. Sınır aşılıyorsa bütün transaction geri alınır. Aşılmıyorsa rezerv kimliği isteyen servise döner.

Misafirde 3, 4 ve 5. adımlar ile 6. adımdaki kredi rezervi yoktur, yalnızca frende yer ayrılır.

Aynı anahtarla iki istek aynı anda gelirse `tbl_spendings` satırını yalnızca biri ekleyebilir. Diğeri ekleyemeyince satırı yeniden okur. Rezerv isteği var olan kaydın cevabını döner, iptal isteği bulduğu kaydı iptal eder. Misafirde tekrarı önleyen tek kural budur.

### Kesinleştirme (`message.completed` ya da `media.completed` olayı)

1. `billing` olayı dinler. `tbl_processed_events` tablosunda varsa durur.
2. `tbl_spendings` satırı varsa bildirilen tutarla güncellenir. Günün sayacını düzeltmek kilit sırası yüzünden transaction'ın son adımına kalır. Bu adım rezervin durumuna bakmaz, misafirde yalnızca bu adım vardır. Satır da rezerv de yoksa olay atlanır. Olayda `reservation_id` boşsa mesaj kredi sisteminden öncesine ya da kaydı silinmiş bir misafire aittir. Doluysa bir kayıt kaybolmuş demektir, bunu uyarı olarak log'a yazıyorum.
3. Rezerv `settled` ya da `cancelled` ise kredi düşülmez. `open` ya da `expired` ise devam eder: süresi dolduktan sonra gelen haber de kesinleştirilir, çünkü kullanıcı hizmeti almış, sağlayıcıya ödeme yapılmıştır (karar 2026-12-09).
4. Gerçek kredi yalnızca `cost`'tan hesaplanır. Ücretli mesajda hoş geldin dışındaki krediler, ücretsiz mesajda önce hoş geldin kredisi kullanılır. Aynı gruptaki tahsislerden süresi en erken dolan önce düşer. Maliyet rezervi aşarsa ve bu krediler yetmezse ücretli mesajda hoş geldin kredisine de geçilir. Gerekirse birden çok `spend` satırı yazılır.
5. Rezerv açılırken geçerli olan tahsis, cevap sürerken süresi dolmuş olsa da kullanılır ve hepsinden önce o düşer. Sonradan başlayan cevaplar bu krediyi kullanamaz. Sona kalsaydı bu cevap onların ayırdığı krediyi harcar, süresi dolan kredi de yanardı (karar 2026-12-19).
6. Düşülen tutar en fazla şu kadardır: açık rezervde kendi ayırdığı tutar ile kullanılabilir kredinin toplamı, süresi dolmuş rezervde yalnızca kullanılabilir kredi. Zamanı geçmiş rezerv, saatlik iş onu henüz `expired` yapmamış olsa da süresi dolmuş sayılır. 5. adımdaki tahsisin kalanı da bu hesaba girer. Saatlik iş o tahsisi kapattıysa geri açılmaz. Kalan fark `uncovered_millicredits` sütununa platform gideri olarak yazılır. Başka rezervlerin ayırdığı krediye dokunulmaz.
7. Rezerv `settled` olur, `actual_millicredits`, `uncovered_millicredits` ve `closed_at` dolar.
8. Olay `tbl_processed_events` tablosuna yazılır. (`credit.settled` yayınlanması planlanmıştır, dinleyeni çıkınca bu adıma eklenir.)
9. Bütün adımlar aynı transaction içindedir: ya hepsi olur ya hiçbiri.

### İptal (`message.failed` ya da `media.failed` olayı)

Rezerv `open` ise `cancelled` olur, `closed_at` dolar. Rezerv zaten `expired` ise değişmez (kredi süre dolunca serbest kalmıştı). Kredi düşülmez. Sağlayıcı bize ücret kesmiş olsa bile kullanıcıdan alınmaz; bu maliyet `usage`'da platformun kaybı olarak görünür. Frene ise yazılır.

Model hiç çağrılmadıysa olay çıkmaz. O zaman `chat` iptal ucunu çağırır, rezerv `cancelled` olur ve frendeki yer de geri verilir. Harcaması geç öğrenilen cevapta olay en fazla 1 saat bekleyebilir. O sırada `chat` iptal ucunu çağırmaz. Kredi 15 dakikada serbest kalır, frendeki tahmin ise olay gelene kadar durur (karar 2026-12-19).

Görsel işinde `media.failed` (`not_started`) modele hiç gidilmediğini söyler ve iptal gibi işlenir. Rezerv açıksa iptal edilir. Olayda `reservation_id` boşsa `billing` rezerv isteğine hiç cevap vermemiş olabilir. O zaman kayıt yoksa iptal izi yazılır, sonradan gelen rezerv açılmaz. İz yazılırken aynı iş için rezerv açılırsa iz yazılamaz, olay o rezervi iptal eder. `reservation_id` doluysa ama kayıt yoksa bir kayıt kaybolmuştur. Bunu uyarı olarak log'a yazarım ve iz bırakmam, yoksa kayıp görünmez olurdu (karar 2026-12-21).

Kullanıcının cevabı durdurması iptal değildir: `message.completed` (`finish_reason = cancelled`) olarak gelir ve o ana kadar üretilen kısım kadar kesinleştirilir (karar 2026-12-09).

### Saatlik iş

`billing-worker` her saat çalıştırır. Her çalışma alanı ayrı bir transaction'dır.

- `expires_at` zamanı geçmiş `open` rezervler `expired` olur.
- Süresi dolmuş ve kalanı sıfırdan büyük tahsisler için kalan miktar kadar bir `expire` satırı yazılır. Çalışma alanının, tahsisin süresi dolmadan başlamış ve sonucu hâlâ gelmemiş bir işi varsa (`tbl_spendings`'te `open`) tahsis bekler. Kuyruk saatlerce dursa bile cevap başladığında geçerli olan krediden düşer. Sonucu hiç gelmeyen iş 7 günde silindiği için bekleme en fazla 7 gün sürer (karar 2026-12-19). Bakiye süresi dolan krediyi zaten saymaz.
- 7 günü geçen `tbl_spendings` ve 24 saati geçen `tbl_idempotency_keys` satırları silinir.

### Hoş geldin kredisi

Üyenin ilk bakiye ya da rezerv isteğinde `tbl_welcome_settings`'teki miktarla bir `trial` satırı yazılır. Başlangıçta 500 kredidir. `source_ref` çalışma alanının kimliğidir, bu yüzden aynı anda gelen iki istek iki kredi yazamaz. Kredi süresizdir. Yöneticinin bakiyeye bakması kredi yazmaz (karar 2026-12-19).

Yönetici krediyi kapatabilir ve miktarını değiştirebilir (#953, karar 2026-12-27). Verilmiş kredi değişmez, bitene kadar kullanılır. Kredi kapalıyken gelen alan `tbl_welcome_skips`'e yazılır ve ayar sonradan açılsa da kredi almaz. Rezerv kredi ya da günlük sınır yüzünden açılmasa da bu karar kalır. Karar üyelik anında değil, üyenin ilk isteğinde verilir. Site açılışta bakiyeyi okuduğu için ikisi arasında çoğu zaman saniyeler vardır.

### Elle kredi ve geri alma

Yönetici tek seferde en fazla 10 dolarlık (10.000.000 milikredi) kredi verir, `adjustment` satırı yazılır. Geri almada yalnızca `adjustment` ve `trial` tahsislerinin harcanmamış ve rezerve ayrılmamış kısmı `revoke` satırıyla düşer. Satın alınan kredinin iadesini ödemeyle birlikte tasarlayacağım (karar 2026-12-19).

### Hesap silme (`user.deleted` olayı)

Çalışma alanları `tbl_deleted_accounts`'a yazılır ve kredi notları silinir. Kredi tutarlarına muhasebecinin cevabı gelene kadar dokunulmaz ([saklama süreleri](../../docs/DATA_RETENTION.md)). `tbl_spendings` satırları zaten 7 günde silinir.

Silme sırasında süren cevap, bittiğinde krediden yine düşer. 7 gün sonra saatlik iş, hesabın kapanmış rezervlerinden mesaj numarasını (`ref_id`) kaldırır. Bundan sonra gelen bir sonuç rezerviyle eşleşmez ve atlanır, tutarı `usage`'da kalır (karar 2026-12-19).

`tbl_deleted_accounts` satırı bu serviste 3 yıl sonra da silinmez. Alanın defteri durduğu sürece kapalı kalması gerekir, yoksa o alana yeniden hoş geldin kredisi yazılabilir.

## Plan, paket ve abonelik

> Abonelik ve dönem tablolarını ödeme tablolarıyla birlikte yeniden tasarlayacağım (#359). Aşağıdaki hali taslaktır. O zaman şunlara karar vereceğim: ödemesi alınamayan yenileme, dönem ortasında plan değişikliği (dönemde `plan_id` tutmak), fiyatın para birimi (ADR 0006) ve satış anındaki kredi oranının kopyası. Yenileme, üyeye önceden bildirilen fiyatla yapılacak. Yoksa panele yanlış yazılan bir fiyat kayıtlı kartlardan çekilebilir.

Plan ve paket, herkese aynı olan **menüdür**. Abonelik, bir çalışma alanının bir planı **almasıdır**. Abonelik her ay yeni bir **dönemle** yenilenir. Her dönem, o ayın fiyatını ve kredisini kopya olarak tutar. Böylece menüdeki fiyat sonradan değişse de geçmiş kayıtlar bozulmaz.

Örnek: Ayşe 1 Aralık'ta Temel plana (20 $, 1000 kredi) abone olur. Aralık dönemi açılır ve hesabına 1000 kredi girer. 1 Ocak'ta Temel planın fiyatı 25 $ olur. Ocak dönemi 25 $ ile açılır, Aralık dönemi 20 $ olarak kalır.

### `tbl_plans` — planlar (menü)

Bu tablo açık (#963). Yönetici planları panelden ekler ve değiştirir. Aboneliğin tabloları henüz yok.

| Sütun | Tür | Boş olabilir mi | Açıklama |
| --- | --- | --- | --- |
| `id` | uuid | hayır | Birincil anahtar. |
| `name` | text | hayır | Ekranda görünen ad, ör. "Temel". |
| `price_usd_cents` | bigint | hayır | Aylık güncel fiyat, dolar cent olarak (20 $ = `2000`). Vergi dahildir. |
| `millicredits` | bigint | hayır | Her ay verilecek kredi. Kredi oranı değişince ekrandaki sayı değişir, değeri değişmez. |
| `features` | text[] | hayır | Plana dahil ek özellikler. Sohbet her planda vardır, listede yazmaz. Boş liste olabilir. İzin denetimi henüz yok, satışla birlikte gelecek. |
| `is_active` | boolean | hayır | Satışa açık mı? Plan silinmez, `false` yapılır. |
| `created_at` | timestamptz | hayır | Oluşturulma zamanı. |
| `updated_at` | timestamptz | hayır | Son değişiklik zamanı. Panel okuduğu değeri geri gönderir, plan o arada değiştiyse kayıt reddedilir. |

Kurallar:

- `name` benzersizdir (UNIQUE). Tekrar gelen ekleme isteği bu yüzden ikinci plan açmaz.
- `price_usd_cents > 0`, `millicredits > 0` (CHECK).
- `features` yalnızca `image` ve `video` değerlerini içerebilir (CHECK). Uç şimdilik yalnızca `image` kabul eder, çünkü video yok.
- Satışa açık planın kredisi fiyatından ucuza gelmelidir. Buna kod bakar.
- Migration iki taslak plan yazar: Temel (10 $, 6.000 kredi) ve Pro (20 $, 13.000 kredi, görsel). İkisi de satışa kapalıdır.

### `tbl_credit_packs` — ek kredi paketleri (menü)

Bu tablo da açık (#964). Sütunları ve kuralları `tbl_plans` ile aynıdır, yalnızca `features` yoktur ve `millicredits` bir kez verilir. Paket kredisinin süreli olup olmayacağına karar vermediğim için süre sütunu yok. Migration satışa kapalı tek bir taslak yazar (10 $, 6.000 kredi).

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

Abonelik `canceled` olur, `canceled_at` dolar. Kullanıcı, parasını ödediği dönemin sonuna kadar kredisini kullanmaya devam eder. Dönem bitince abonelik kredisi saatlik işle düşer (bkz. kredi akışları).

### Abonelik bitince ek paket kredisi

Ek paket kredisi abonelikten bağımsızdır. Abonelik bitse de süresi dolana kadar kullanılır. Bakiye hesabı abonelik durumuna bakmaz, yalnızca tahsislerin süresine bakar.

## Verilen kararlar

- Kredi girişi ve kredi düşüşü ayrı tablolarda tutulur. Girişler her zaman pozitif, düşüşler her zaman negatiftir.
- Her düşüş, hangi tahsisten düştüğünü gösterir. Ücretli mesaj hoş geldin dışındaki krediden, ücretsiz mesaj önce hoş geldin kredisinden harcar. Aynı gruptaki tahsislerden süresi en erken dolan önce harcanır (karar 2026-12-19).
- Kredi miktarları tam sayıdır (`bigint`) ve milikredi tutulur. Float kullanılmaz. Plan ve paket menüsündeki kredi de milikredi tutulur, yoksa kredi oranı değişince paketler eski sayıda kalırdı. Satış kaydına o anki oran ve ekranda yazan kredi de kopyalanacak.
- Mesajın hangi modelle üretildiği ve dolar maliyeti burada tutulmaz. Bunlar `usage` servisinin işidir. `billing` kaç kredi düştüğünü bilir, dolar tutarını yalnızca günlük fren için 7 gün tutar.
- Başka servislerin kimlikleri (`workspace_id`, `ref_id`) sütun olarak tutulur ama FK değildir.
- `source_ref` FK değildir, çünkü kaynağa göre farklı tabloları gösterir (abonelik dönemi, ödeme). Tekrarı UNIQUE kuralı engeller.
- Fiyat ve kredi, satış anında kayda kopyalanır. Menüdeki fiyat değişince geçmiş kayıtlar değişmez.
- Fiyat zammı mevcut abonelere bir sonraki yenilemede uygulanır.
- İptal edilen abonelik, ödenmiş dönemin sonuna kadar sürer, sonra yenilenmez.
- Ek paket yalnızca geçerli aboneliği (`active` ya da `canceled`) olan çalışma alanlarına satılır. Aboneliği olmayan üye hoş geldin kredisini ve yöneticinin verdiği krediyi kullanır.
- Plan ve paket silinmez, `is_active = false` yapılır.
- Fiyatlar dolar cent olarak tutulur, tahsilat o günün kuruyla TL yapılır (yasal teyit ve ADR 0006 bekliyor).

- Olayla dolar maliyeti (`cost`, USD mikro-cent) gelir; `billing` bunu krediye kendisi çevirir. Model fiyatlarının kopyası bu serviste tutulmaz. Ücretsiz deneme mesajında `reservation_id` boştur. `billing` bu olayda kredi düşmez ama tutarı günlük frene yazar (karar 2026-12-19). Olayı `reservation_id` ile değil `(source, ref_id)` ile eşler. Kredi sistemi gelmeden önceki olaylar `billing`'in kuyruğunda birikti. Onların ne rezervi ne fren kaydı var, bu yüzden atlanır.
- Rezervin süresi işe göre değişir: isteyen servisin bildirdiği süre sınırı + 10 dakika pay. Süresi dolmuş rezerve geç gelen "tamamlandı" haberi yine kesinleştirilir; geç gelen "hata" haberi bir şey değiştirmez. İlke: rezerv bir güvencedir, fatura gerçek kullanımdır (karar 2026-12-09).

## Açık sorular

- Ek paket kredisinin bir son kullanma tarihi olacak mı, yoksa süresiz mi?
- Fiyat zammı abonelere ne kadar önce ve nasıl bildirilmeli (tüketici mevzuatı, avukat/danışman)?
- Dönem ortasında plan değişikliği (Temel → Pro ya da tersi) nasıl olacak?
- Yenilemede ödeme başarısız olursa abonelik hangi duruma geçecek? Ödeme tablolarıyla birlikte karar verilecek.
